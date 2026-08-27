# checkmate

**pytest for your data.** Declare what "valid" means for each column in a
`rules.json` config, then run it against any CSV like a test suite: a
pass/fail line per row, a pytest-style summary, and an exit code CI can
key off of.

```bash
python checkmate.py data.csv --rules rules.json
python checkmate.py data.csv --rules rules.json --fix cleaned.csv
python checkmate.py data.csv --rules rules.json --report report.html
python checkmate.py data.csv --rules rules.json --stats
```

## Why config-driven

The `csv_validator` sibling project hardcodes its rules by sniffing column
*names* (`email` in the header means "check it like an email"). checkmate
instead reads a JSON config that says explicitly what each column is and
what "valid" means for it — no naming convention required, and it works on
data you didn't design.

## rules.json

```json
{
  "columns": {
    "name":        { "type": "text",  "required": true },
    "email":       { "type": "email", "required": true, "unique": true },
    "signup_date": { "type": "date",  "required": true },
    "phone":       { "type": "phone", "required": false },
    "salary":      { "type": "number", "required": true, "min": 0, "max": 300000 },
    "employee_id": { "type": "text",  "required": true, "unique": true, "pattern": "EMP-\\d{4}" }
  }
}
```

Per column:

| Key | Meaning |
| --- | --- |
| `type` | `text`, `email`, `date` (`YYYY-MM-DD`), `phone` (`206-555-1234`, `(206) 555-1234`, or `2065551234`), or `number` |
| `required` | fail the row if the cell is empty |
| `min` / `max` | numeric bounds, `type: number` only |
| `pattern` | a regex the (stripped) value must fully match |
| `unique` | fail every occurrence after the first seen value in that column |

A cell can fail more than one way — a bad email that also breaks a custom
`pattern` reports both.

## Output

```
$ python checkmate.py sample_dirty.csv --rules rules.json
sample_dirty.csv .FFFFFF
FAILED row 3, col 'email': "amy@@example.com" — invalid email
FAILED row 4, col 'signup_date': "2023-02-29" — not a valid date (expected YYYY-MM-DD)
FAILED row 4, col 'phone': "206.555.0000" — invalid phone number
FAILED row 5, col 'name': "" — required field is empty
FAILED row 5, col 'salary': "-500" — below min (0)
FAILED row 6, col 'email': "dana@example" — invalid email
FAILED row 6, col 'signup_date': "2024-13-01" — not a valid date (expected YYYY-MM-DD)
FAILED row 6, col 'phone': "+1 206-555-1234" — invalid phone number
FAILED row 6, col 'salary': "999999" — above max (300000)
FAILED row 7, col 'email': "bob@example.com" — duplicate value (first seen row 2)
FAILED row 7, col 'employee_id': "EMP-0001" — duplicate value (first seen row 2)
FAILED row 8, col 'employee_id': "EMP-0002" — duplicate value (first seen row 3)
==== 7 rows, 1 passed, 6 failed in 0.00s ====
```

Row numbers match the line in the actual file (the header is row 1).

## Exit codes

`0` when every row passes, `1` when any row fails or the CSV/rules file
can't be read — the same convention every CI system already understands:

```yaml
# GitHub Actions
- name: Validate data
  run: python checkmate.py data/customers.csv --rules rules.json
```

## `--fix`: clean-up mode

Writes a cleaned copy of the CSV and logs every change it made:

- strips leading/trailing whitespace from every cell
- normalizes any `phone` column to `XXX-XXX-XXXX` when it can recover
  exactly 10 digits
- normalizes any `date` column to `YYYY-MM-DD` from common formats
  (`01/31/2024`, `01-31-2024`, `January 31, 2024`, ...)
- drops exact-duplicate rows (compared after the cleanup above)

```
$ python checkmate.py sample_dirty.csv --rules rules.json --fix cleaned.csv
Cleaned CSV written to cleaned.csv (1 duplicate rows dropped, 8 changes logged)
  row 3, phone: '(206) 555-9876' -> '206-555-9876' (normalized phone)
  row 7: dropped (exact duplicate)
  ...
```

`--fix` cleans up formatting and duplicates; it does not silently "fix" a
value that's simply invalid (a malformed email is still reported as a
failure by the main run) — that's a decision worth a human's eyes.

## `--report`: HTML report

Writes a self-contained `report.html` (summary cards + a table of every
failing cell, or a green "all rows passed" banner) — no dependencies, just
string formatting.

## `--stats`: data profiling

Per column: fill rate, distinct-value count, and the most common value.

```
==== column stats ====
column                fill %   unique  most common
name                   85.7%        5  'Bob Smith' (x2)
email                 100.0%        6  'bob@example.com' (x2)
```

## Tests

```bash
pytest test_checkmate.py -v
```

75 tests: unit tests for every type check, the rules-config loader, the
validator, the stats engine, and `--fix`'s normalizers — plus end-to-end
tests that write real temp CSV/rules files with `tmp_path`, run the whole
CLI through `main()`, and assert on the actual stdout/exit code/output
files, the same way you'd test a real command-line tool.

## Files

- `checkmate.py` — the tool
- `rules.json` — an example rules config
- `sample_clean.csv` / `sample_dirty.csv` — matching sample data
- `test_checkmate.py` — the test suite

---
I got help from Claude!
