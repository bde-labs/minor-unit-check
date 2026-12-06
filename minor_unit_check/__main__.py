from .cli import run_cli
import sys

raise SystemExit(run_cli(sys.argv[1:]))
