import json
import sys
from pathlib import Path
from typing import TextIO

from .checker import check_document
from .models import InputError
from .validation import parse_json

USAGE = "Usage: python3 -B -m minor_unit_check [--json] FILE...\nOffline synthetic checker; not accounting, tax, or payments advice.\n"


def run_cli(argv: list[str], stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    files = []
    json_mode = False
    options = True
    help_requested = False
    try:
        for arg in argv:
            if options and arg == "--":
                options = False
            elif options and arg in ("-h", "--help"):
                help_requested = True
            elif options and arg == "--json":
                json_mode = True
            elif options and arg.startswith("-"):
                raise InputError("unknown option")
            else:
                files.append(arg)
        if help_requested:
            stdout.write(USAGE)
            return 0
        if not files:
            raise InputError("at least one file is required")
        findings = []
        records = 0
        for name in files:
            try:
                content = Path(name).read_text(encoding="utf-8")
            except (OSError, UnicodeError, ValueError) as exc:
                raise InputError(f"cannot read file: {name!r}") from exc
            count, current = check_document(parse_json(content), name)
            records += count
            findings.extend(current)
        errors = sum(f.severity == "error" for f in findings)
        warnings = sum(f.severity == "warning" for f in findings)
        if json_mode:
            stdout.write(json.dumps({"files": files, "findings": [f.as_dict() for f in findings], "summary": {"records": records, "errors": errors, "warnings": warnings}}, indent=2) + "\n")
        else:
            for f in findings:
                stdout.write(f"{f.file}:{f.id} {f.check} {f.severity}: {f.message}\n")
        return 1 if errors else 0
    except InputError as exc:
        stderr.write(f"error: {exc}\n")
        return 2


def main_cli() -> int:
    """Console-script entry point: run run_cli() on the process arguments."""
    return run_cli(sys.argv[1:])
