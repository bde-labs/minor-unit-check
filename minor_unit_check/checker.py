from typing import Any

from decimal import Decimal, localcontext, ROUND_HALF_UP, ROUND_HALF_EVEN
from fractions import Fraction

from .models import Finding, InputError
from .tables import ISO, CLDR, STRIPE, exponent, iso_exponent, load_tables
from .validation import validate


def fmt(value: object) -> str:
    if isinstance(value, Decimal):
        if value == 0:
            return "0"
        return format(value, "f")
    if isinstance(value, int) and not isinstance(value, bool):
        # str(int) fails past sys.get_int_max_str_digits() (4300 by default).
        # Decimal(int) and its formatting have no such limit.
        return format(Decimal(value), "f")
    return str(value)


def loss(value: Decimal) -> str:
    return fmt(value.normalize())


def dp(value: Decimal) -> int:
    return max(0, -value.as_tuple().exponent)


def scale_to_minor(value: Decimal, scale: int) -> int:
    sign, digits, exp = value.as_tuple()
    if not isinstance(exp, int):
        raise ValueError("non-finite decimal")
    shift = exp + scale
    if shift < 0:
        raise ValueError("excess fractional digits")
    # int(Decimal) avoids the int/str digit limit that int("...") has.
    magnitude = int(Decimal((0, digits, 0))) if digits else 0
    scaled = magnitude * (10 ** shift)
    return -scaled if sign else scaled


def round_exact(value: Fraction, places: int, mode: str) -> Decimal:
    """Round an exact rational to `places` decimals with no precision limit.

    Decimal.quantize and Decimal division depend on the context precision.
    Large inputs then raise InvalidOperation or double-round. Integer
    arithmetic gives the correctly rounded result for any input size.
    """
    negative = value < 0
    scaled = abs(value) * (10 ** places)
    quotient, remainder = divmod(scaled.numerator, scaled.denominator)
    twice = 2 * remainder
    if twice > scaled.denominator or (twice == scaled.denominator and (mode == ROUND_HALF_UP or quotient % 2 == 1)):
        quotient += 1
    # Decimal(int) has no int/str digit limit; str(quotient) fails past
    # sys.get_int_max_str_digits() (4300 by default).
    digits = Decimal(quotient).as_tuple().digits
    return Decimal((1 if negative else 0, digits, -places))


def exact_prec(*values: Decimal) -> int:
    """Return a context precision that holds any sum or difference of values exactly."""
    finite = [v for v in values if v != 0]
    if not finite:
        return 34
    high = max(v.adjusted() for v in finite)
    low = min(int(v.as_tuple().exponent) for v in values)
    return max(34, high - low + 2)


def check_document(doc: Any, file_label: str) -> tuple[int, list[Finding]]:
    tables = load_tables()
    validate(doc, tables)
    findings: list[Finding] = []
    def add(r: dict[str, Any], check: str, severity: str, expected: object, stated: object, detail: str = "") -> None:
        expected, stated = fmt(expected), fmt(stated)
        message = f"expected {expected}; stated {stated}"
        if detail:
            message += f"; {detail}"
        findings.append(Finding(file_label, r["id"], check, severity, expected, stated, message))

    try:
        with localcontext() as ctx:
            ctx.prec = 34
            for r in doc["records"]:
                code, kind, table = r["currency"], r["kind"], r["table"]
                e = exponent(tables, table, code)
                iso_e = iso_exponent(tables, code)
                target = r["stated"]["target_currency"] if kind == "convert" else code
                iso = tables[ISO]
                if kind == "convert" and code != target and code not in iso["current"]:
                    src_hist = iso["historic"].get(code)
                    if src_hist is None:
                        add(r, "code-date", "error", "known ISO currency", code)
                    elif r["date"] > src_hist["parallel_until"]:
                        add(r, "code-date", "error", f"{code} on or before {src_hist['parallel_until']}", r["date"])
                if target not in iso["current"]:
                    hist = iso["historic"].get(target)
                    if hist is None:
                        add(r, "code-date", "error", "known ISO currency", target)
                    elif r["date"] >= hist["withdrawn"]:
                        severity = "warning" if r["date"] <= hist["parallel_until"] else "error"
                        add(r, "code-date", severity, f"{target} before {hist['withdrawn']}", r["date"])
                if table == CLDR and iso_e is not None and e != iso_e:
                    add(r, "exponent", "warning", iso_e, e, "ISO and CLDR exponents differ")
                if "major" in r:
                    major = Decimal(r["major"])
                    check_e = iso_e if kind == "display" else e
                    if check_e is not None:
                        if dp(major) > check_e:
                            add(r, "exponent", "error", f"at most {check_e} decimal places", r["major"])
                        elif kind != "convert" and "minor" in r:
                            expected_minor = scale_to_minor(major, check_e)
                            if r["minor"] != expected_minor:
                                add(r, "exponent", "error", expected_minor, r["minor"])
                if kind == "display":
                    mode = ROUND_HALF_UP if r["rounding"] == "half_up" else ROUND_HALF_EVEN
                    rounded = round_exact(Fraction(major), e, mode)
                    shown_values = [Decimal(r["display"])] if "display" in r else []
                    ctx.prec = exact_prec(major, rounded, *shown_values)
                    if table == CLDR and iso_e is not None and iso_e > e and rounded != major:
                        add(r, "display-loss", "error", major, rounded, f"loss {loss(abs(rounded - major))}")
                    if "display" in r and Decimal(r["display"]) != rounded:
                        shown = Decimal(r["display"])
                        add(r, "display-loss", "error", rounded, shown, f"loss {loss(abs(shown - major))}")
                if kind == "convert":
                    stated = r["stated"]
                    target_e = iso_exponent(tables, target)
                    mode = ROUND_HALF_UP if r["rounding"] == "half_up" else ROUND_HALF_EVEN
                    rate = Decimal(tables["fixed_rates"][f"{code}->{target}"]["rate"])
                    expected = round_exact(Fraction(major) / Fraction(rate), target_e, mode)
                    actual = Decimal(stated["major"])
                    detail = ""
                    if "inverted_rate" in stated:
                        detail = f"inverted_rate {stated['inverted_rate']}"
                    elif dp(actual) > target_e:
                        detail = "excess decimal places"
                    elif actual != expected:
                        for k in ("0.51", "0.511", "0.5112", "0.5113", "0.51129", "0.51130"):
                            if round_exact(Fraction(major) * Fraction(k), target_e, mode) == actual:
                                detail = f"shortened inverted rate {k}"
                                break
                        else:
                            detail = "conversion mismatch"
                    if detail:
                        add(r, "convert-and-processor", "error", expected, actual, detail)
                    if "minor" in stated:
                        expected_minor = scale_to_minor(expected, target_e)
                        if stated["minor"] != expected_minor:
                            add(r, "convert-and-processor", "error", expected_minor, stated["minor"])
                if table == STRIPE and kind in ("charge", "payout", "ledger"):
                    stripe = tables[STRIPE]
                    if (code in stripe["legacy_two_decimal"] or (code in stripe["payout_divisible_by_100"] and kind == "payout")) and r["minor"] % 100:
                        add(r, "convert-and-processor", "error", "minor divisible by 100", r["minor"])
    except (ArithmeticError, ValueError, OverflowError) as exc:
        raise InputError("number cannot be calculated") from exc
    return len(doc["records"]), findings
