"""Customer data."""

import pytest

from helpers import CUSTOMER, CUSTOMER_HEADER, customer


def test_good_record_is_cleaned(run):
    assert len(customer(run)["cleaned"]) == 1


@pytest.mark.parametrize("column, before, after", [
    ("name", "  RAHIM   AHMED  ", "Rahim Ahmed"),
    ("email", "  Rahim@X.COM ", "rahim@x.com"),
    ("phone", "017-1111 1111", "01711111111"),
    ("phone", "0134 / 421 / 4969", "01344214969"),
    ("city", "DHAKA", "Dhaka"),
    ("city", "chittagong", "Chattogram"),
    ("date", "03/04/2026", "2026-04-03"),
    ("date", "03-10-2025", "2025-03-10"),
    ("date", "15-Mar-2025", "2025-03-15"),
])
def test_automatic_corrections(run, column, before, after):
    assert customer(run, **{column: before})["cleaned"][column].iloc[0] == after


@pytest.mark.parametrize("column, value, reason", [
    ("customer_id", "", "Missing customer_id"),
    ("email", "", "Missing email"),
    ("email", "not-an-email", "Invalid email"),
    ("email", "two@@x.com", "Invalid email"),
    ("amount", "", "Missing amount"),
    ("amount", "unknown", "Invalid amount"),
    ("amount", "-500", "Negative amount"),
    ("date", "31/02/2026", "Invalid date"),
    ("date", "31/13/2025", "Invalid date"),
    ("date", "not-a-date", "Invalid date"),
])
def test_problems_go_to_review(run, column, value, reason):
    result = customer(run, **{column: value})
    assert len(result["review"]) == 1
    assert reason in result["review"]["_review_reason"].iloc[0]


def test_missing_name_is_rejected_and_kept_as_received(run):
    result = customer(run, name="", email="  UPPER@X.COM ")
    assert len(result["errors"]) == 1
    assert result["errors"]["email"].iloc[0] == "  UPPER@X.COM "


def test_missing_phone_is_accepted(run):
    assert len(customer(run, phone="")["cleaned"]) == 1


def test_all_problems_in_a_record_are_listed(run):
    reason = customer(run, email="", amount="-5", date="nope")["review"]["_review_reason"].iloc[0]
    for problem in ["Missing email", "Negative amount", "Invalid date"]:
        assert problem in reason


@pytest.mark.parametrize("second", [
    ["C1", "Karim", "k@x.com", "018", "Dhaka", "5", "15/03/2026"],
    ["C2", "Karim", "R@X.COM", "018", "Dhaka", "5", "15/03/2026"],
], ids=["same customer ID", "same email in capitals"])
def test_every_row_in_a_duplicate_group_goes_to_review(run, second):
    first = ["C1", "Rahim", "r@x.com", "017", "Dhaka", "5", "15/03/2026"]
    assert len(run(CUSTOMER_HEADER, [first, second], CUSTOMER)["review"]) == 2


def test_corrections_in_review_rows_are_logged(run):
    # The email is missing, so the row goes to review, but the name is still tidied
    # there. A fix that appears in an output file must also appear in the change log.
    result = customer(run, email="", name="  RAHIM  ")
    assert len(result["review"]) == 1
    assert result["review"]["name"].iloc[0] == "Rahim"
    # two fixes: the name, and the date 15/03/2026 -> 2026-03-15
    assert len(result["changes"]) == 2
    assert set(result["changes"]["applied_to"]) == {"Review file"}
    assert result["summary"]["Automatic Fixes"].iloc[0] == 2


def test_rejected_rows_are_never_logged(run):
    result = customer(run, name="", email="  UPPER@X.COM ")
    assert len(result["errors"]) == 1
    assert len(result["changes"]) == 0
