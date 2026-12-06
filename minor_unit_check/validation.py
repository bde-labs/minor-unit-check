import json
import re
from typing import Any
from datetime import date
from decimal import Decimal

from .models import InputError
from .tables import ISO, CLDR, STRIPE, exponent


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError("duplicate JSON key")
        result[key] = value
    return result


def _constant(value: str) -> None:
    raise InputError("invalid JSON constant")


def parse_json(text: str) -> Any:
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant)
    except (ValueError, RecursionError) as exc:
        raise InputError("invalid JSON") from exc


def _match(value: Any, pattern: str) -> bool:
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def validate(doc: Any, tables: dict[str, Any]) -> Any:
    if not isinstance(doc, dict) or set(doc) != {"records"} or not isinstance(doc["records"], list):
        raise InputError("invalid document")
    ids = set()
    allowed = {"id", "date", "currency", "table", "kind", "major", "minor", "display", "rounding", "stated"}
    for r in doc["records"]:
        if not isinstance(r, dict) or set(r) - allowed:
            raise InputError("invalid record keys")
        if not _match(r.get("id"), r"[A-Za-z0-9._-]+") or r["id"] in ids:
            raise InputError("invalid or duplicate id")
        ids.add(r["id"])
        if not _match(r.get("date"), r"[0-9]{4}-[0-9]{2}-[0-9]{2}"):
            raise InputError("invalid date")
        try:
            date.fromisoformat(r["date"])
        except ValueError as exc:
            raise InputError("invalid date") from exc
        if not _match(r.get("currency"), r"[A-Z]{3}"):
            raise InputError("invalid currency")
        if not isinstance(r.get("table"), str) or r["table"] not in (ISO, CLDR, STRIPE):
            raise InputError("invalid table")
        exponent(tables, r["table"], r["currency"])
        if not isinstance(r.get("kind"), str) or r["kind"] not in ("charge", "payout", "ledger", "display", "convert"):
            raise InputError("invalid kind")
        stated = r.get("stated", {})
        if not isinstance(stated, dict) or set(stated) - {"target_currency", "major", "minor", "inverted_rate"}:
            raise InputError("invalid stated keys")
        if r["kind"] != "convert" and stated:
            raise InputError("stated is only allowed for conversions")
        for obj, fields in ((r, ("major", "display")), (stated, ("major", "inverted_rate"))):
            for field in fields:
                if field in obj and not _match(obj[field], r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?"):
                    raise InputError("invalid decimal")
        if "inverted_rate" in stated and Decimal(stated["inverted_rate"]) <= 0:
            raise InputError("invalid inverted rate")
        for obj in (r, stated):
            if "minor" in obj and (not isinstance(obj["minor"], int) or isinstance(obj["minor"], bool)):
                raise InputError("invalid minor")
        if "rounding" in r and r["rounding"] not in ("half_up", "half_even"):
            raise InputError("invalid rounding")
        kind = r["kind"]
        if kind in ("charge", "payout", "ledger") and ("minor" not in r or "display" in r):
            raise InputError("invalid record fields")
        if kind in ("display", "convert") and ("major" not in r or "rounding" not in r):
            raise InputError("missing record fields")
        if kind == "convert":
            target = stated.get("target_currency")
            if "display" in r or not _match(target, r"[A-Z]{3}") or "major" not in stated or f"{r['currency']}->{target}" not in tables["fixed_rates"]:
                raise InputError("invalid conversion")
    return doc
