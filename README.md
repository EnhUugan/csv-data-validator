# CSV Data Validator

A command-line tool that scans a CSV file for common data-quality problems and reports exactly which row and column each one is in.

Built with the Python standard library and tested with pytest.

> **Status:** in development.

## Why

Bad data in a CSV usually fails silently. This tool surfaces the problems up front, with a report you can act on, instead of finding them downstream.

## Checks

| Check | What it flags |
|---|---|
| Email | Addresses that don't match a valid email pattern |
| Date | Values that aren't real dates or don't match the expected format |
| Phone | Numbers that aren't valid 10-digit US phone numbers |
| Duplicates | Rows that repeat an earlier row |
| Missing | Empty cells in columns that are required |

## Usage

```bash
python validate.py data.csv
```

## Running the tests

```bash
pytest
```

## Built with

- Python (standard library: `csv`, `re`, `argparse`)
- pytest
