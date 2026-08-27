"""checkmate — pytest for your data.

Declare validation rules for a CSV's columns in a JSON config, then run
them against the file like a test suite: pass/fail per row, a pytest-style
summary line, and an exit code CI can key off of.

Usage:
    python checkmate.py data.csv --rules rules.json
    python checkmate.py data.csv --rules rules.json --fix cleaned.csv
    python checkmate.py data.csv --rules rules.json --report report.html
    python checkmate.py data.csv --rules rules.json --stats
"""

import argparse
import csv
import json
import re
import sys
import time
from collections import Counter, namedtuple
from datetime import datetime
from html import escape


# ---------------------------------------------------------------------------
# Column type checks. Each takes an already-stripped, non-empty string.
# ---------------------------------------------------------------------------

EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}")
DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
PHONE_PATTERNS = (
    re.compile(r"\d{3}-\d{3}-\d{4}"),
    re.compile(r"\(\d{3}\) \d{3}-\d{4}"),
    re.compile(r"\d{10}"),
)


def is_email(value):
    return EMAIL_RE.fullmatch(value) is not None


def is_date(value):
    """True if value is a real calendar date written as YYYY-MM-DD."""
    match = DATE_RE.fullmatch(value)
    if match is None:
        return False
    year, month, day = (int(part) for part in match.groups())
    if not 1 <= month <= 12:
        return False
    return 1 <= day <= _days_in_month(year, month)


def _days_in_month(year, month):
    if month == 2:
        return 29 if _is_leap_year(year) else 28
    if month in (4, 6, 9, 11):
        return 30
    return 31


def _is_leap_year(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def is_phone(value):
    return any(pattern.fullmatch(value) for pattern in PHONE_PATTERNS)


def is_number(value):
    try:
        float(value)
        return True
    except ValueError:
        return False


def is_text(value):
    return True


TYPE_CHECKS = {
    "email": (is_email, "invalid email"),
    "date": (is_date, "not a valid date (expected YYYY-MM-DD)"),
    "phone": (is_phone, "invalid phone number"),
    "number": (is_number, "not a number"),
    "text": (is_text, "invalid text"),
}


# ---------------------------------------------------------------------------
# Rules config
# ---------------------------------------------------------------------------

def load_rules(path):
    """Load and sanity-check a rules.json config; exit with a clear message on error."""
    try:
        with open(path, encoding="utf-8") as file:
            config = json.load(file)
    except FileNotFoundError:
        sys.exit(f"Could not find rules file {path}")
    except json.JSONDecodeError as error:
        sys.exit(f"{path} is not valid JSON: {error}")

    columns = config.get("columns")
    if not isinstance(columns, dict) or not columns:
        sys.exit(f"{path} must define a non-empty 'columns' object")

    for name, spec in columns.items():
        col_type = spec.get("type", "text")
        if col_type not in TYPE_CHECKS:
            sys.exit(
                f"Column {name!r}: unknown type {col_type!r} "
                f"(expected one of {sorted(TYPE_CHECKS)})"
            )
        pattern = spec.get("pattern")
        if pattern is not None:
            try:
                re.compile(pattern)
            except re.error as error:
                sys.exit(f"Column {name!r}: invalid regex pattern {pattern!r}: {error}")

    return columns


# ---------------------------------------------------------------------------
# CSV loading
# ---------------------------------------------------------------------------

def read_csv(path):
    """Return (fieldnames, rows) for a CSV file; exit with a clear message on error."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            if reader.fieldnames is None:
                sys.exit(f"{path} is empty")
            return reader.fieldnames, list(reader)
    except FileNotFoundError:
        sys.exit(f"Could not find {path}")
    except PermissionError:
        sys.exit(f"Could not read {path}: permission denied")
    except UnicodeDecodeError:
        sys.exit(f"Could not read {path}: not valid UTF-8 text")


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

RowResult = namedtuple("RowResult", ["row_number", "failures"])


def check_cell(spec, value):
    """Return a list of failure reasons for one cell; [] if it passes."""
    stripped = "" if value is None else value.strip()
    required = spec.get("required", False)

    if stripped == "":
        return ["required field is empty"] if required else []

    reasons = []
    col_type = spec.get("type", "text")
    check, message = TYPE_CHECKS[col_type]
    if not check(stripped):
        reasons.append(message)
    elif col_type == "number":
        number = float(stripped)
        if "min" in spec and number < spec["min"]:
            reasons.append(f"below min ({spec['min']})")
        if "max" in spec and number > spec["max"]:
            reasons.append(f"above max ({spec['max']})")

    pattern = spec.get("pattern")
    if pattern is not None and re.fullmatch(pattern, stripped) is None:
        reasons.append(f"does not match pattern {pattern!r}")

    return reasons


def validate(rows, rules):
    """Check every row against rules. Return (row_results, elapsed_seconds)."""
    seen_unique = {column: {} for column, spec in rules.items() if spec.get("unique")}
    row_results = []
    start = time.perf_counter()

    for row_number, row in enumerate(rows, start=2):  # header is row 1
        failures = []
        for column, spec in rules.items():
            value = row.get(column)
            for reason in check_cell(spec, value):
                failures.append((column, value, reason))

            if spec.get("unique"):
                stripped = "" if value is None else value.strip()
                if stripped != "":
                    tracker = seen_unique[column]
                    if stripped in tracker:
                        failures.append(
                            (column, value, f"duplicate value (first seen row {tracker[stripped]})")
                        )
                    else:
                        tracker[stripped] = row_number

        row_results.append(RowResult(row_number, failures))

    return row_results, time.perf_counter() - start


# ---------------------------------------------------------------------------
# pytest-style reporting
# ---------------------------------------------------------------------------

def print_results(filename, row_results, rows_checked, elapsed, out=None):
    """Print the dot line, one FAILED line per failure, and the summary. Return failed count."""
    out = sys.stdout if out is None else out
    dots = "".join("F" if r.failures else "." for r in row_results)
    print(f"{filename} {dots}", file=out)

    failed = 0
    for r in row_results:
        if not r.failures:
            continue
        failed += 1
        for column, value, reason in r.failures:
            display = "" if value is None else value
            print(f'FAILED row {r.row_number}, col {column!r}: "{display}" — {reason}', file=out)

    passed = rows_checked - failed
    print(f"==== {rows_checked} rows, {passed} passed, {failed} failed in {elapsed:.2f}s ====", file=out)
    return failed


# ---------------------------------------------------------------------------
# Stats / data profiling
# ---------------------------------------------------------------------------

def compute_stats(fieldnames, rows):
    """Return {column: {fill_rate, unique_count, most_common, most_common_count}}."""
    stats = {}
    total = len(rows)
    for column in fieldnames:
        non_empty = [
            row.get(column).strip()
            for row in rows
            if row.get(column) is not None and row.get(column).strip() != ""
        ]
        counter = Counter(non_empty)
        most_common, most_common_count = counter.most_common(1)[0] if counter else ("", 0)
        stats[column] = {
            "fill_rate": (len(non_empty) / total * 100) if total else 0.0,
            "unique_count": len(counter),
            "most_common": most_common,
            "most_common_count": most_common_count,
        }
    return stats


def print_stats(fieldnames, stats, out=None):
    out = sys.stdout if out is None else out
    print("\n==== column stats ====", file=out)
    print(f"{'column':<20} {'fill %':>7} {'unique':>8}  most common", file=out)
    for column in fieldnames:
        s = stats[column]
        common = f"{s['most_common']!r} (x{s['most_common_count']})" if s["most_common_count"] else "-"
        print(f"{column:<20} {s['fill_rate']:>6.1f}% {s['unique_count']:>8}  {common}", file=out)


# ---------------------------------------------------------------------------
# --fix mode: normalize and de-dupe
# ---------------------------------------------------------------------------

DATE_INPUT_FORMATS = (
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%Y/%m/%d",
    "%B %d, %Y",
    "%b %d, %Y",
)


def normalize_date(value):
    """Return value reformatted as YYYY-MM-DD, or None if no known format matches."""
    for fmt in DATE_INPUT_FORMATS:
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def normalize_phone(value):
    """Return value reformatted as XXX-XXX-XXXX if it has exactly 10 digits, else None."""
    digits = re.sub(r"\D", "", value)
    if len(digits) != 10:
        return None
    return f"{digits[0:3]}-{digits[3:6]}-{digits[6:10]}"


def fix_rows(fieldnames, rows, rules):
    """Strip whitespace, normalize phone/date columns, and drop exact-duplicate rows.

    Return (cleaned_rows, change_log).
    """
    cleaned = []
    log = []
    seen_fingerprints = set()

    for row_number, row in enumerate(rows, start=2):
        new_row = {}
        for column in fieldnames:
            value = row.get(column)
            if value is None:
                new_row[column] = ""
                continue
            stripped = value.strip()
            if stripped != value:
                log.append(f"row {row_number}, {column}: stripped whitespace ({value!r} -> {stripped!r})")
            new_row[column] = stripped

        for column, spec in rules.items():
            value = new_row.get(column, "")
            if value == "":
                continue
            col_type = spec.get("type", "text")
            if col_type == "phone":
                normalized = normalize_phone(value)
                if normalized and normalized != value:
                    log.append(f"row {row_number}, {column}: {value!r} -> {normalized!r} (normalized phone)")
                    new_row[column] = normalized
            elif col_type == "date":
                normalized = normalize_date(value)
                if normalized and normalized != value:
                    log.append(f"row {row_number}, {column}: {value!r} -> {normalized!r} (normalized date)")
                    new_row[column] = normalized

        fingerprint = tuple(new_row.get(column, "") for column in fieldnames)
        if fingerprint in seen_fingerprints:
            log.append(f"row {row_number}: dropped (exact duplicate)")
            continue
        seen_fingerprints.add(fingerprint)
        cleaned.append(new_row)

    return cleaned, log


def write_csv(path, fieldnames, rows):
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


# ---------------------------------------------------------------------------
# --report mode: HTML report
# ---------------------------------------------------------------------------

def render_report(filename, row_results, rows_checked, elapsed):
    """Return a self-contained HTML report string."""
    failed = sum(1 for r in row_results if r.failures)
    passed = rows_checked - failed
    pass_rate = (passed / rows_checked * 100) if rows_checked else 0.0

    failure_rows = [
        "<tr>"
        f"<td>{r.row_number}</td>"
        f"<td>{escape(column)}</td>"
        f"<td>{escape('' if value is None else value)}</td>"
        f"<td>{escape(reason)}</td>"
        "</tr>"
        for r in row_results
        for column, value, reason in r.failures
    ]

    if failure_rows:
        failures_html = (
            '<table class="failures">'
            "<tr><th>Row</th><th>Column</th><th>Value</th><th>Reason</th></tr>"
            + "".join(failure_rows)
            + "</table>"
        )
    else:
        failures_html = '<p class="all-pass">All rows passed. No failures found.</p>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>checkmate report - {escape(filename)}</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Arial, sans-serif; margin: 2rem; background: #f7f7f9; color: #1a1a1a; }}
  h1 {{ margin-bottom: 0.25rem; }}
  .meta {{ color: #666; margin-bottom: 1.5rem; }}
  .summary {{ display: flex; gap: 1rem; margin-bottom: 2rem; }}
  .card {{ background: white; border-radius: 8px; padding: 1rem 1.5rem; box-shadow: 0 1px 3px rgba(0,0,0,0.1); min-width: 120px; }}
  .card .value {{ font-size: 1.8rem; font-weight: 700; }}
  .card .label {{ color: #666; font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.03em; }}
  .card.pass .value {{ color: #1a7f37; }}
  .card.fail .value {{ color: #c0392b; }}
  table.failures {{ width: 100%; border-collapse: collapse; background: white; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
  table.failures th, table.failures td {{ text-align: left; padding: 0.5rem 0.75rem; border-bottom: 1px solid #eee; }}
  table.failures th {{ background: #fafafa; }}
  table.failures tr:not(:first-child) {{ background: #fff8f8; }}
  table.failures tr:not(:first-child):hover {{ background: #ffecec; }}
  table.failures td:nth-child(4) {{ color: #c0392b; }}
  .all-pass {{ background: #eaf7ec; color: #1a7f37; padding: 1rem 1.5rem; border-radius: 8px; font-weight: 600; }}
</style>
</head>
<body>
  <h1>checkmate report</h1>
  <div class="meta">{escape(filename)} &middot; generated in {elapsed:.2f}s</div>
  <div class="summary">
    <div class="card"><div class="value">{rows_checked}</div><div class="label">Rows checked</div></div>
    <div class="card pass"><div class="value">{passed}</div><div class="label">Passed</div></div>
    <div class="card fail"><div class="value">{failed}</div><div class="label">Failed</div></div>
    <div class="card"><div class="value">{pass_rate:.1f}%</div><div class="label">Pass rate</div></div>
  </div>
  {failures_html}
</body>
</html>
"""


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_arg_parser():
    parser = argparse.ArgumentParser(
        prog="checkmate",
        description="checkmate - pytest for your data. Validate a CSV against declarative rules.",
    )
    parser.add_argument("csv_file", help="the CSV file to validate")
    parser.add_argument("--rules", required=True, help="path to a rules.json config")
    parser.add_argument("--fix", metavar="OUTPUT_CSV", help="write a cleaned copy of the CSV here")
    parser.add_argument("--report", metavar="OUTPUT_HTML", help="write an HTML report here")
    parser.add_argument("--stats", action="store_true", help="print per-column profiling stats")
    return parser


def parse_args(argv=None):
    return build_arg_parser().parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    rules = load_rules(args.rules)
    fieldnames, rows = read_csv(args.csv_file)

    row_results, elapsed = validate(rows, rules)
    failed = print_results(args.csv_file, row_results, len(rows), elapsed)

    if args.stats:
        print_stats(fieldnames, compute_stats(fieldnames, rows))

    if args.report:
        with open(args.report, "w", encoding="utf-8") as file:
            file.write(render_report(args.csv_file, row_results, len(rows), elapsed))
        print(f"\nReport written to {args.report}")

    if args.fix:
        cleaned_rows, log = fix_rows(fieldnames, rows, rules)
        write_csv(args.fix, fieldnames, cleaned_rows)
        dropped = len(rows) - len(cleaned_rows)
        print(f"\nCleaned CSV written to {args.fix} ({dropped} duplicate rows dropped, {len(log)} changes logged)")
        for entry in log:
            print(f"  {entry}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

# I got help from Claude!
