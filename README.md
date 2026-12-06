# minor-unit-check

Catch money records whose amounts break currency minor-unit exponents, display rounding, fixed conversions or processor divisibility rules.

[![Checks](https://github.com/bde-labs/minor-unit-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/minor-unit-check/actions/workflows/checks.yml) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

An offline checker for synthetic money records. It compares declared amounts with curated currency exponents, display rounding, a fixed conversion, and selected processor rules. It does not download data or write files.

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.10+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/minor-unit-check minor-unit-check records.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/minor-unit-check
minor-unit-check --json records.json

# Or clone the repository and run the module on bundled samples
git clone https://github.com/bde-labs/minor-unit-check.git && cd minor-unit-check
python3 -B -m minor_unit_check samples/valid.json
python3 -B -m minor_unit_check --json samples/fail.json
bash check
```

Example output for `python3 -B -m minor_unit_check samples/fail.json` (exit status 1; `samples/valid.json` prints nothing and exits 0):

```text
samples/fail.json:err-jpy-frac exponent error: expected at most 0 decimal places; stated 5.5
samples/fail.json:err-usd-minor exponent error: expected 1234; stated 1235
samples/fail.json:err-iqd-display display-loss error: expected 1234.567; stated 1235; loss 0.433
samples/fail.json:err-bgn-post code-date error: expected BGN before 2026-01-01; stated 2026-02-01
samples/fail.json:err-conv-wrong convert-and-processor error: expected 51.13; stated 51.12; shortened inverted rate 0.5112
samples/fail.json:err-proc-isk-501 convert-and-processor error: expected minor divisible by 100; stated 501
...
```

## Usage and exit codes

Pass one or more JSON files containing a `records` list. Each record declares an ID, date, currency, table, and kind. Amounts in major units are decimal strings; minor units are integers. Display and conversion records also declare `rounding` as `half_up` or `half_even`. See the samples for examples. Exit status is 0 for no errors, 1 for findings with errors, and 2 for invalid input. Warnings alone exit 0. Display rounding and conversion use exact decimal arithmetic, so decimal-string amounts of any length are checked without a fixed precision limit. Computed minor amounts in findings are formatted without that limit. JSON integers (`minor`) in input are still limited by the Python runtime integer-string limit (4300 digits by default).

## Bundled data

The bundled data is a small curated selection, not a complete currency registry:

- ISO 4217 List One dated 2026-09-17, List Three, and Amendment 180.
- Unicode CLDR release 49, `currencyData/fractions`.
- Stripe Supported currencies documentation snapshot dated 2026-12-01; this model treats UGX as a special case requiring divisibility by 100.
- ISO 4217 Amendment 180 for the fixed BGN to EUR rate. As of 2026-12-01, the SIX amendment overview was stale and its page linked no later amendment; this limits what was verified about Amendment 180's status. The amendment leaves rounding as a declared input here.

Synthetic records only. This is not accounting, tax, or payments advice. Processor rules are a dated snapshot of vendor documentation and can change. No processor is recommended.

## Contributing

Bug reports, dated data-source updates, and new synthetic records are welcome. Open an issue at https://github.com/bde-labs/minor-unit-check/issues or start a conversation at https://github.com/bde-labs/minor-unit-check/discussions. Run `bash check` before you send a pull request.
