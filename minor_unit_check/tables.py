import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .models import InputError

ISO = "iso4217:2026-09-17"
CLDR = "cldr:49"
STRIPE = "processor:stripe-2026-12-01"
GROUPS = ("zero_decimal", "legacy_two_decimal", "payout_divisible_by_100", "standard_two_decimal")


def load_tables() -> dict[str, Any]:
    """Load and validate the bundled data before processing a document."""
    try:
        # Reuse the input parser so duplicate keys and non-finite numbers fail closed.
        from .validation import parse_json
        data = parse_json(Path(__file__).with_name("tables.json").read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError
        iso, cldr, stripe, rates = (data[key] for key in (ISO, CLDR, STRIPE, "fixed_rates"))
        for section in (iso, cldr, stripe, rates):
            if not isinstance(section, dict) or not isinstance(section["source"], str) or not section["source"]:
                raise ValueError
        def code(value: Any) -> bool:
            return isinstance(value, str) and re.fullmatch(r"[A-Z]{3}", value) is not None
        def exp(value: Any) -> bool:
            return type(value) is int and 0 <= value <= 9
        def valid_date(value: Any) -> bool:
            return isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is not None and date.fromisoformat(value).isoformat() == value
        current, historic, digits = iso["current"], iso["historic"], cldr["digits"]
        if not all(isinstance(item, dict) for item in (current, historic, digits)):
            raise ValueError
        if not all(code(k) and exp(v) for mapping in (current, digits) for k, v in mapping.items()) or not exp(cldr["default"]):
            raise ValueError
        for key, entry in historic.items():
            if not code(key) or key in current or not isinstance(entry, dict) or not exp(entry["exponent"]) or not valid_date(entry["withdrawn"]) or not valid_date(entry["parallel_until"]) or entry["withdrawn"] > entry["parallel_until"] or entry["replaced_by"] not in current or not isinstance(entry["source"], str) or not entry["source"]:
                raise ValueError
        seen: set[str] = set()
        for group in GROUPS:
            values = stripe[group]
            if not isinstance(values, list) or not all(code(v) for v in values) or len(set(values)) != len(values) or seen.intersection(values):
                raise ValueError
            seen.update(values)
        for pair, entry in rates.items():
            if pair == "source":
                continue
            if not isinstance(pair, str) or re.fullmatch(r"[A-Z]{3}->[A-Z]{3}", pair) is None or not isinstance(entry, dict):
                raise ValueError
            source, target = pair.split("->")
            rate = entry["rate"]
            if source not in current and source not in historic or target not in current and target not in historic:
                raise ValueError
            if not isinstance(rate, str) or re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", rate) is None or Decimal(rate) <= 0 or not valid_date(entry["effective"]) or not valid_date(entry["parallel_until"]) or not isinstance(entry["source"], str) or not entry["source"]:
                raise ValueError
        return data
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, RecursionError, InvalidOperation) as exc:
        raise InputError("cannot load tables") from exc


def iso_exponent(tables: dict[str, Any], code: str) -> int | None:
    iso = tables[ISO]
    if code in iso["current"]:
        return iso["current"][code]
    historic = iso["historic"].get(code)
    return historic["exponent"] if historic else None


def exponent(tables: dict[str, Any], table: str, code: str) -> int:
    if table == ISO:
        result = iso_exponent(tables, code)
        if result is None:
            raise InputError("unknown currency for table")
        return result
    if table == CLDR:
        return tables[CLDR]["digits"].get(code, tables[CLDR]["default"])
    stripe = tables[STRIPE]
    for group in GROUPS:
        if code in stripe[group]:
            return 0 if group == "zero_decimal" else 2
    raise InputError("unknown currency for table")
