"""Tests for preserving unsubscribe, block and consent flags when merging duplicates."""

import pandas as pd
import pytest

from cleaner.checks.merge import merge_duplicate_rows
from cleaner.errors import CleanerError
from cleaner.pipeline import clean_file
from cleaner.settings.validate import check_settings


def _run_merge(rows, columns_settings, groups, index=None):
    cleaned = pd.DataFrame(rows, index=index if index is not None else list(range(2, 2 + len(rows))))
    original = cleaned.copy()
    changes = pd.DataFrame(columns=["source_row", "record_id", "column", "old_value", "new_value", "action", "applied_to"])
    settings = {"columns": columns_settings, "duplicate_groups": groups}
    return merge_duplicate_rows(cleaned, original, changes, settings)


def _group(cols, survivor="first", on_conflict="review"):
    return {"columns": cols, "action": "merge", "survivor": survivor, "on_conflict": on_conflict}


def test_yes_on_removed_row_wins_and_is_not_conflict():
    rows = [
        {"email": "a@example.com", "name": "Alice", "unsubscribed": "no"},
        {"email": "a@example.com", "name": "Alice", "unsubscribed": "yes"},
    ]
    out, changes, merged_away, conflicts = _run_merge(
        rows,
        {"email": {"type": "email"}, "name": {}, "unsubscribed": {}},
        [_group(["email"])],
    )
    assert out.loc[2, "unsubscribed"] == "yes"
    assert 3 in merged_away
    assert conflicts == {}
    assert "kept from the duplicate on row 3: unsubscribed must not be lost" in set(changes["action"])


def test_yes_on_kept_row_stays_without_conflict_or_extra_log():
    rows = [
        {"email": "a@example.com", "name": "Alice", "unsubscribed": "YES"},
        {"email": "a@example.com", "name": "Alice", "unsubscribed": "no"},
    ]
    out, changes, merged_away, conflicts = _run_merge(
        rows,
        {"email": {"type": "email"}, "name": {}, "unsubscribed": {}},
        [_group(["email"])],
    )
    assert out.loc[2, "unsubscribed"] == "YES"
    assert 3 in merged_away
    assert conflicts == {}
    assert changes.empty


def test_consent_no_beats_yes_and_synonyms_work():
    rows = [
        {"email": "a@example.com", "marketing_consent": "yes", "do_not_contact": "no"},
        {"email": "a@example.com", "marketing_consent": " Opted Out ", "do_not_contact": " Bounced "},
    ]
    # Unlisted columns still get defaults by name.
    out, changes, merged_away, conflicts = _run_merge(
        rows,
        {"email": {"type": "email"}},
        [_group(["email"])],
    )
    assert out.loc[2, "marketing_consent"] == " Opted Out "
    assert out.loc[2, "do_not_contact"] == " Bounced "
    assert conflicts == {}
    actions = set(changes["action"])
    assert "kept from the duplicate on row 3: marketing_consent must not be lost" in actions
    assert "kept from the duplicate on row 3: do_not_contact must not be lost" in actions


def test_block_precedence_over_consent_in_column_name():
    rows = [
        {"email": "a@example.com", "unsubscribed_consent": "no"},
        {"email": "a@example.com", "unsubscribed_consent": "1"},
    ]
    out, changes, _, conflicts = _run_merge(rows, {"email": {}}, [_group(["email"])])
    assert out.loc[2, "unsubscribed_consent"] == "1"
    assert conflicts == {}
    assert "kept from the duplicate on row 3: unsubscribed_consent must not be lost" in set(changes["action"])


def test_three_rows_winning_value_on_last_row():
    rows = [
        {"email": "a@example.com", "city": "Dhaka", "opt-out": "no"},
        {"email": "a@example.com", "city": "", "opt-out": "0"},
        {"email": "a@example.com", "city": "", "opt-out": "x"},
    ]
    out, changes, merged_away, conflicts = _run_merge(
        rows,
        {"email": {}, "city": {}, "opt-out": {}},
        [_group(["email"], survivor="most_complete")],
    )
    assert out.loc[2, "opt-out"] == "x"
    assert set(merged_away) == {3, 4}
    assert conflicts == {}
    assert "kept from the duplicate on row 4: opt-out must not be lost" in set(changes["action"])


def test_chain_across_two_duplicate_groups_keeps_unsubscribe():
    rows = [
        {"email": "a@example.com", "phone": "", "unsubscribed": "no"},
        {"email": "a@example.com", "phone": "555-1234", "unsubscribed": "yes"},
        {"email": "other@example.com", "phone": "555-1234", "unsubscribed": "no"},
    ]
    out, changes, merged_away, conflicts = _run_merge(
        rows,
        {"email": {}, "phone": {}, "unsubscribed": {}},
        [_group(["email"], survivor="first"), _group(["phone"], survivor="last", on_conflict="keep")],
    )
    # Row 3 merges into row 2 (group 1), giving row 2 phone="555-1234" and unsubscribed="yes".
    # Then row 2 merges into row 4 (group 2), so row 4 must keep unsubscribed="yes".
    assert out.loc[4, "unsubscribed"] == "yes"
    assert set(merged_away) == {2, 3}
    assert conflicts == {}
    actions = list(changes["action"])
    assert "kept from the duplicate on row 3: unsubscribed must not be lost" in actions
    assert "kept from the duplicate on row 2: unsubscribed must not be lost" in actions


def test_merge_wins_off_uses_normal_merge_conflict():
    rows = [
        {"email": "a@example.com", "unsubscribed": "no"},
        {"email": "a@example.com", "unsubscribed": "yes"},
    ]
    out, changes, _, conflicts = _run_merge(
        rows,
        {"email": {}, "unsubscribed": {"merge_wins": "off"}},
        [_group(["email"], on_conflict="review")],
    )
    assert out.loc[2, "unsubscribed"] == "no"
    assert 2 in conflicts
    assert changes.empty


def test_unknown_merge_wins_raises_cleaner_error():
    settings = {"columns": {"email": {"type": "email"}, "flag": {"merge_wins": "maybe"}}}
    with pytest.raises(CleanerError, match="merge_wins"):
        check_settings(settings)


def test_unclear_value_goes_to_review_even_when_on_conflict_keep():
    rows = [
        {"email": "a@example.com", "unsubscribed": "no"},
        {"email": "a@example.com", "unsubscribed": "maybe"},
    ]
    _, _, _, conflicts = _run_merge(
        rows,
        {"email": {}, "unsubscribed": {}},
        [_group(["email"], on_conflict="keep")],
    )
    assert 2 in conflicts
    assert "maybe" in conflicts[2]


def test_unclear_value_with_winning_value_keeps_winner_and_reviews():
    rows = [
        {"email": "a@example.com", "subscribed": "maybe"},
        {"email": "a@example.com", "subscribed": "no"},
    ]
    out, _, _, conflicts = _run_merge(
        rows,
        {"email": {}, "subscribed": {}},
        [_group(["email"], on_conflict="keep")],
    )
    assert out.loc[2, "subscribed"] == "no"
    assert 2 in conflicts
    assert "maybe" in conflicts[2]


def test_pipeline_without_flag_columns_merges_normally(tmp_path):
    csv_path = tmp_path / "leads.csv"
    csv_path.write_text("email,name,city\na@example.com,Alice,Dhaka\na@example.com,Alice,\n", encoding="utf-8-sig")
    settings = {
        "columns": {"email": {"type": "email"}, "name": {}, "city": {}},
        "duplicate_groups": [_group(["email"])],
        "excel_report": False,
    }
    result = clean_file(csv_path, settings, "test_leads", tmp_path / "out")
    cleaned = pd.read_csv(result["folder"] / "test_leads_cleaned.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    errors = pd.read_csv(result["folder"] / "test_leads_errors.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    assert len(cleaned) == 1
    assert len(errors) == 1
    assert cleaned.loc[0, "city"] == "Dhaka"


@pytest.mark.parametrize("column", ["Unsub", "Opted Out", "No Contact", "Do  Not Contact", "do.not.email"])
def test_more_spellings_of_a_block_column_keep_the_refusal(column):
    rows = [{"email": "a@example.com", column: "no"}, {"email": "a@example.com", column: "yes"}]
    out, _, _, _ = _run_merge(rows, {"email": {}}, [_group(["email"])])
    assert out.loc[2, column] == "yes"


def test_flag_column_recognised_by_its_alias():
    rows = [{"email": "a@example.com", "mail_flag": "no"}, {"email": "a@example.com", "mail_flag": "yes"}]
    columns = {"email": {}, "mail_flag": {"aliases": ["Unsubscribed"]}}
    out, _, _, _ = _run_merge(rows, columns, [_group(["email"])])
    assert out.loc[2, "mail_flag"] == "yes"
