"""Tests for checkmate.py. Run with: pytest test_checkmate.py -v"""

import csv
import json

import pytest

from checkmate import (
    RowResult,
    check_cell,
    compute_stats,
    fix_rows,
    is_date,
    is_email,
    is_number,
    is_phone,
    load_rules,
    main,
    normalize_date,
    normalize_phone,
    parse_args,
    print_results,
    print_stats,
    read_csv,
    render_report,
    validate,
    write_csv,
)


# ---------------------------------------------------------------------------
# Type checks
# ---------------------------------------------------------------------------

def test_is_email_accepts_ordinary_address():
    assert is_email("bob@example.com")


def test_is_email_rejects_double_at():
    assert not is_email("bob@@example.com")


def test_is_date_accepts_leap_day():
    assert is_date("2024-02-29")


def test_is_date_rejects_non_leap_february_29():
    assert not is_date("2023-02-29")


def test_is_date_rejects_month_thirteen():
    assert not is_date("2024-13-01")


def test_is_phone_accepts_all_three_formats():
    assert is_phone("206-555-1234")
    assert is_phone("(206) 555-1234")
    assert is_phone("2065551234")


def test_is_phone_rejects_dotted_format():
    assert not is_phone("206.555.1234")


def test_is_number_accepts_negative_and_decimal():
    assert is_number("-500")
    assert is_number("3.14")


def test_is_number_rejects_non_numeric():
    assert not is_number("abc")


# ---------------------------------------------------------------------------
# check_cell
# ---------------------------------------------------------------------------

def test_check_cell_required_empty_fails():
    assert check_cell({"required": True}, "") == ["required field is empty"]


def test_check_cell_optional_empty_passes():
    assert check_cell({"required": False}, "   ") == []


def test_check_cell_none_value_treated_as_empty():
    assert check_cell({"required": True}, None) == ["required field is empty"]


def test_check_cell_email_valid_passes():
    assert check_cell({"type": "email"}, "bob@example.com") == []


def test_check_cell_email_invalid_fails():
    assert check_cell({"type": "email"}, "bob@@example.com") == ["invalid email"]


def test_check_cell_number_within_bounds_passes():
    assert check_cell({"type": "number", "min": 0, "max": 100}, "50") == []


def test_check_cell_number_below_min_fails():
    assert check_cell({"type": "number", "min": 0}, "-5") == ["below min (0)"]


def test_check_cell_number_above_max_fails():
    assert check_cell({"type": "number", "max": 100}, "150") == ["above max (100)"]


def test_check_cell_non_numeric_skips_bounds_check():
    # A non-numeric value only reports "not a number", not a bounds failure too.
    assert check_cell({"type": "number", "min": 0}, "abc") == ["not a number"]


def test_check_cell_text_type_has_no_format_check():
    assert check_cell({"type": "text"}, "anything at all !!!") == []


def test_check_cell_pattern_match_passes():
    assert check_cell({"pattern": r"EMP-\d{4}"}, "EMP-0001") == []


def test_check_cell_pattern_mismatch_fails():
    reasons = check_cell({"pattern": r"EMP-\d{4}"}, "EMP-1")
    assert len(reasons) == 1
    assert "does not match pattern" in reasons[0]


def test_check_cell_type_and_pattern_both_reported():
    reasons = check_cell({"type": "email", "pattern": r".+@company\.com"}, "bob@@x.com")
    assert "invalid email" in reasons
    assert any("pattern" in r for r in reasons)


# ---------------------------------------------------------------------------
# load_rules
# ---------------------------------------------------------------------------

def test_load_rules_parses_valid_config(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"columns": {"name": {"type": "text", "required": True}}}))
    rules = load_rules(str(path))
    assert rules == {"name": {"type": "text", "required": True}}


def test_load_rules_missing_file_exits(tmp_path):
    with pytest.raises(SystemExit):
        load_rules(str(tmp_path / "missing.json"))


def test_load_rules_invalid_json_exits(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text("{not valid json")
    with pytest.raises(SystemExit):
        load_rules(str(path))


def test_load_rules_missing_columns_key_exits(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"nope": {}}))
    with pytest.raises(SystemExit):
        load_rules(str(path))


def test_load_rules_unknown_type_exits(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"columns": {"x": {"type": "bogus"}}}))
    with pytest.raises(SystemExit):
        load_rules(str(path))


def test_load_rules_bad_regex_exits(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"columns": {"x": {"pattern": "("}}}))
    with pytest.raises(SystemExit):
        load_rules(str(path))


# ---------------------------------------------------------------------------
# read_csv
# ---------------------------------------------------------------------------

def test_read_csv_reads_fieldnames_and_rows(tmp_path):
    path = tmp_path / "data.csv"
    path.write_text("name,email\nBob,bob@example.com\n")
    fieldnames, rows = read_csv(str(path))
    assert fieldnames == ["name", "email"]
    assert rows == [{"name": "Bob", "email": "bob@example.com"}]


def test_read_csv_missing_file_exits(tmp_path):
    with pytest.raises(SystemExit):
        read_csv(str(tmp_path / "missing.csv"))


def test_read_csv_empty_file_exits(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("")
    with pytest.raises(SystemExit):
        read_csv(str(path))


# ---------------------------------------------------------------------------
# validate
# ---------------------------------------------------------------------------

def test_validate_counts_a_clean_file():
    rules = {"email": {"type": "email", "required": True}}
    rows = [{"email": "a@x.com"}, {"email": "b@x.com"}]
    row_results, _ = validate(rows, rules)
    assert all(not r.failures for r in row_results)


def test_validate_flags_row_with_failure():
    rules = {"email": {"type": "email", "required": True}}
    rows = [{"email": "a@x.com"}, {"email": "not-an-email"}]
    row_results, _ = validate(rows, rules)
    assert row_results[0].failures == []
    assert len(row_results[1].failures) == 1


def test_validate_row_numbers_start_at_two():
    rules = {"name": {"required": True}}
    rows = [{"name": "Bob"}, {"name": "Amy"}]
    row_results, _ = validate(rows, rules)
    assert [r.row_number for r in row_results] == [2, 3]


def test_validate_unique_constraint_flags_duplicate_value():
    rules = {"email": {"type": "email", "unique": True}}
    rows = [{"email": "a@x.com"}, {"email": "a@x.com"}]
    row_results, _ = validate(rows, rules)
    assert row_results[0].failures == []
    column, value, reason = row_results[1].failures[0]
    assert reason == "duplicate value (first seen row 2)"


def test_validate_unique_constraint_ignores_empty_values():
    rules = {"phone": {"type": "phone", "unique": True, "required": False}}
    rows = [{"phone": ""}, {"phone": ""}]
    row_results, _ = validate(rows, rules)
    assert all(not r.failures for r in row_results)


def test_validate_returns_elapsed_time():
    rules = {"name": {"required": True}}
    _, elapsed = validate([{"name": "Bob"}], rules)
    assert elapsed >= 0


# ---------------------------------------------------------------------------
# print_results (pytest-style output)
# ---------------------------------------------------------------------------

def test_print_results_dot_line_shows_pass_and_fail(capsys):
    row_results = [RowResult(2, []), RowResult(3, [("email", "bad", "invalid email")])]
    print_results("data.csv", row_results, 2, 0.01)
    out = capsys.readouterr().out
    assert out.startswith("data.csv .F\n")


def test_print_results_failed_line_format(capsys):
    row_results = [RowResult(8, [("email", "bob@@site.com", "invalid email")])]
    print_results("data.csv", row_results, 1, 0.01)
    out = capsys.readouterr().out
    assert 'FAILED row 8, col \'email\': "bob@@site.com"' in out
    assert "invalid email" in out


def test_print_results_summary_line_counts(capsys):
    row_results = [RowResult(2, []), RowResult(3, [("x", "y", "bad")])]
    failed = print_results("data.csv", row_results, 2, 0.5)
    out = capsys.readouterr().out
    assert failed == 1
    assert "2 rows, 1 passed, 1 failed" in out


def test_print_results_none_value_displays_as_empty_string(capsys):
    row_results = [RowResult(2, [("name", None, "required field is empty")])]
    print_results("data.csv", row_results, 1, 0.0)
    out = capsys.readouterr().out
    assert 'col \'name\': ""' in out


# ---------------------------------------------------------------------------
# compute_stats / print_stats
# ---------------------------------------------------------------------------

def test_compute_stats_fill_rate():
    rows = [{"name": "Bob"}, {"name": ""}, {"name": "Amy"}, {"name": None}]
    stats = compute_stats(["name"], rows)
    assert stats["name"]["fill_rate"] == 50.0


def test_compute_stats_unique_count():
    rows = [{"id": "1"}, {"id": "1"}, {"id": "2"}]
    stats = compute_stats(["id"], rows)
    assert stats["id"]["unique_count"] == 2


def test_compute_stats_most_common_value():
    rows = [{"city": "NYC"}, {"city": "NYC"}, {"city": "LA"}]
    stats = compute_stats(["city"], rows)
    assert stats["city"]["most_common"] == "NYC"
    assert stats["city"]["most_common_count"] == 2


def test_compute_stats_all_empty_column():
    rows = [{"x": ""}, {"x": None}]
    stats = compute_stats(["x"], rows)
    assert stats["x"]["fill_rate"] == 0.0
    assert stats["x"]["unique_count"] == 0
    assert stats["x"]["most_common"] == ""


def test_compute_stats_handles_zero_rows():
    stats = compute_stats(["x"], [])
    assert stats["x"]["fill_rate"] == 0.0


def test_print_stats_prints_all_columns(capsys):
    stats = compute_stats(["name"], [{"name": "Bob"}])
    print_stats(["name"], stats)
    out = capsys.readouterr().out
    assert "name" in out
    assert "100.0%" in out


# ---------------------------------------------------------------------------
# normalize_phone / normalize_date
# ---------------------------------------------------------------------------

def test_normalize_phone_from_plain_digits():
    assert normalize_phone("2065551234") == "206-555-1234"


def test_normalize_phone_from_dotted_format():
    assert normalize_phone("206.555.1234") == "206-555-1234"


def test_normalize_phone_wrong_digit_count_returns_none():
    assert normalize_phone("+1 206-555-1234") is None
    assert normalize_phone("555-1234") is None


def test_normalize_date_from_slash_format():
    assert normalize_date("01/31/2024") == "2024-01-31"


def test_normalize_date_from_month_name_format():
    assert normalize_date("January 31, 2024") == "2024-01-31"


def test_normalize_date_already_iso_returns_same_value():
    assert normalize_date("2024-01-31") == "2024-01-31"


def test_normalize_date_unparseable_returns_none():
    assert normalize_date("not a date") is None


# ---------------------------------------------------------------------------
# fix_rows
# ---------------------------------------------------------------------------

def test_fix_rows_strips_whitespace_and_logs():
    rules = {"name": {"type": "text"}}
    rows = [{"name": "  Bob  "}]
    cleaned, log = fix_rows(["name"], rows, rules)
    assert cleaned == [{"name": "Bob"}]
    assert any("stripped whitespace" in entry for entry in log)


def test_fix_rows_normalizes_phone_and_logs():
    rules = {"phone": {"type": "phone"}}
    rows = [{"phone": "2065551234"}]
    cleaned, log = fix_rows(["phone"], rows, rules)
    assert cleaned == [{"phone": "206-555-1234"}]
    assert any("normalized phone" in entry for entry in log)


def test_fix_rows_normalizes_date_and_logs():
    rules = {"signup_date": {"type": "date"}}
    rows = [{"signup_date": "01/31/2024"}]
    cleaned, log = fix_rows(["signup_date"], rows, rules)
    assert cleaned == [{"signup_date": "2024-01-31"}]
    assert any("normalized date" in entry for entry in log)


def test_fix_rows_drops_exact_duplicates_and_logs():
    rules = {"name": {"type": "text"}}
    rows = [{"name": "Bob"}, {"name": "Bob"}, {"name": "Amy"}]
    cleaned, log = fix_rows(["name"], rows, rules)
    assert cleaned == [{"name": "Bob"}, {"name": "Amy"}]
    assert any("dropped (exact duplicate)" in entry for entry in log)


def test_fix_rows_leaves_clean_row_unlogged():
    rules = {"name": {"type": "text"}}
    rows = [{"name": "Bob"}]
    cleaned, log = fix_rows(["name"], rows, rules)
    assert cleaned == [{"name": "Bob"}]
    assert log == []


def test_write_csv_round_trips(tmp_path):
    path = tmp_path / "out.csv"
    write_csv(str(path), ["name"], [{"name": "Bob"}])
    fieldnames, rows = read_csv(str(path))
    assert fieldnames == ["name"]
    assert rows == [{"name": "Bob"}]


# ---------------------------------------------------------------------------
# render_report (HTML)
# ---------------------------------------------------------------------------

def test_render_report_shows_all_pass_message_when_clean():
    html = render_report("data.csv", [RowResult(2, [])], 1, 0.1)
    assert "All rows passed" in html


def test_render_report_lists_failures():
    html = render_report(
        "data.csv", [RowResult(8, [("email", "bob@@x.com", "invalid email")])], 1, 0.1
    )
    assert "bob@@x.com" in html
    assert "invalid email" in html
    assert "<td>8</td>" in html


def test_render_report_escapes_html_in_values():
    html = render_report(
        "data.csv", [RowResult(2, [("name", "<script>evil()</script>", "bad")])], 1, 0.1
    )
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_render_report_summary_counts():
    row_results = [RowResult(2, []), RowResult(3, [("x", "y", "bad")])]
    html = render_report("data.csv", row_results, 2, 0.1)
    assert "<div class=\"value\">2</div>" in html  # rows checked
    assert "<div class=\"value\">1</div>" in html  # passed and failed both equal 1


# ---------------------------------------------------------------------------
# CLI argument parsing
# ---------------------------------------------------------------------------

def test_parse_args_requires_rules_flag():
    with pytest.raises(SystemExit):
        parse_args(["data.csv"])


def test_parse_args_requires_csv_file():
    with pytest.raises(SystemExit):
        parse_args(["--rules", "rules.json"])


def test_parse_args_defaults_optional_flags():
    args = parse_args(["data.csv", "--rules", "rules.json"])
    assert args.fix is None
    assert args.report is None
    assert args.stats is False


def test_parse_args_reads_all_flags():
    args = parse_args(
        ["data.csv", "--rules", "rules.json", "--fix", "out.csv", "--report", "out.html", "--stats"]
    )
    assert args.fix == "out.csv"
    assert args.report == "out.html"
    assert args.stats is True


# ---------------------------------------------------------------------------
# End-to-end: run the whole tool against temp files, like a real CLI invocation
# ---------------------------------------------------------------------------

RULES_CONFIG = {
    "columns": {
        "name": {"type": "text", "required": True},
        "email": {"type": "email", "required": True, "unique": True},
        "salary": {"type": "number", "required": True, "min": 0},
    }
}


def make_rules_file(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(RULES_CONFIG))
    return str(path)


def make_csv_file(tmp_path, name, rows):
    path = tmp_path / name
    with open(path, "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["name", "email", "salary"])
        writer.writeheader()
        writer.writerows(rows)
    return str(path)


def test_e2e_clean_csv_exits_zero(tmp_path, capsys):
    rules_path = make_rules_file(tmp_path)
    csv_path = make_csv_file(tmp_path, "clean.csv", [
        {"name": "Bob", "email": "bob@x.com", "salary": "50000"},
        {"name": "Amy", "email": "amy@x.com", "salary": "60000"},
    ])
    exit_code = main([csv_path, "--rules", rules_path])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "2 rows, 2 passed, 0 failed" in out


def test_e2e_dirty_csv_exits_nonzero_and_prints_failures(tmp_path, capsys):
    rules_path = make_rules_file(tmp_path)
    csv_path = make_csv_file(tmp_path, "dirty.csv", [
        {"name": "Bob", "email": "not-an-email", "salary": "-10"},
    ])
    exit_code = main([csv_path, "--rules", rules_path])
    out = capsys.readouterr().out
    assert exit_code == 1
    assert "FAILED row 2, col 'email'" in out
    assert "FAILED row 2, col 'salary'" in out
    assert "1 rows, 0 passed, 1 failed" in out


def test_e2e_fix_writes_cleaned_csv_to_disk(tmp_path, capsys):
    rules_path = make_rules_file(tmp_path)
    csv_path = make_csv_file(tmp_path, "messy.csv", [
        {"name": "  Bob  ", "email": "bob@x.com", "salary": "50000"},
        {"name": "Bob", "email": "bob@x.com", "salary": "50000"},
    ])
    fixed_path = tmp_path / "fixed.csv"
    main([csv_path, "--rules", rules_path, "--fix", str(fixed_path)])
    capsys.readouterr()

    fieldnames, rows = read_csv(str(fixed_path))
    assert rows == [{"name": "Bob", "email": "bob@x.com", "salary": "50000"}]


def test_e2e_report_writes_html_file_to_disk(tmp_path, capsys):
    rules_path = make_rules_file(tmp_path)
    csv_path = make_csv_file(tmp_path, "data.csv", [
        {"name": "Bob", "email": "not-an-email", "salary": "50000"},
    ])
    report_path = tmp_path / "report.html"
    main([csv_path, "--rules", rules_path, "--report", str(report_path)])
    capsys.readouterr()

    html = report_path.read_text(encoding="utf-8")
    assert "invalid email" in html
    assert "checkmate report" in html


def test_e2e_stats_prints_column_table(tmp_path, capsys):
    rules_path = make_rules_file(tmp_path)
    csv_path = make_csv_file(tmp_path, "data.csv", [
        {"name": "Bob", "email": "bob@x.com", "salary": "50000"},
    ])
    main([csv_path, "--rules", rules_path, "--stats"])
    out = capsys.readouterr().out
    assert "column stats" in out
    assert "salary" in out


def test_e2e_bad_rules_file_exits_with_error(tmp_path):
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(json.dumps({"columns": {"x": {"type": "not-a-real-type"}}}))
    csv_path = make_csv_file(tmp_path, "data.csv", [{"name": "Bob", "email": "bob@x.com", "salary": "1"}])

    with pytest.raises(SystemExit):
        main([csv_path, "--rules", str(rules_path)])


def test_e2e_missing_csv_file_exits_with_error(tmp_path):
    rules_path = make_rules_file(tmp_path)
    with pytest.raises(SystemExit):
        main([str(tmp_path / "missing.csv"), "--rules", rules_path])
