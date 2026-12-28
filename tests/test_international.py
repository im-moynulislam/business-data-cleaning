"""International data: phones, countries, states, postal codes, companies, names, web addresses, emails, merging."""

import pytest

from cleaner.errors import CleanerError
from cleaner.checks.merge import _norm
from cleaner.rules.company import company_name, consolidate, split_ending
from cleaner.rules.email_kinds import domain_fixes, is_disposable, is_role
from cleaner.rules.geo import format_country, format_postal, format_state, is_postal, to_iso2
from cleaner.rules.intl_phone import format_phone, is_valid_phone, phone_region
from cleaner.rules.names import job_title_case, name_case, strip_honorific
from cleaner.rules.numbers import expand_k, read_number_text
from cleaner.rules.web import clean_url, is_url
from cleaner.profile import profile_table, suggest_settings
import cleaner.api as cc


# ----------------------------------------------------------------- phones

@pytest.mark.parametrize("raw, country, want", [
    ("(415) 555-2671", "US", "+14155552671"),
    ("+1 415-555-2671", "", "+14155552671"),
    ("001 415 555 2671", "US", "+14155552671"),
    ("020 7946 0958", "GB", "+442079460958"),
    ("+44 (0)20 7946 0958", "", "+442079460958"),
    ("030 123456", "DE", "+4930123456"),
    ("06 12 33 91 38", "FR", "+33612339138"),
    ("+90.212.349.96.00", "TR", "+902123499600"),
    ("98765 43210", "IN", "+919876543210"),
    ("(415) 555-2671 ext. 12", "US", "+14155552671;ext=12"),
])
def test_phone_numbers_of_many_countries(raw, country, want):
    assert format_phone(raw, country) == want


def test_a_number_that_is_not_valid_is_left_alone():
    assert format_phone("12345", "US") == "12345"
    assert format_phone("1.4155E+10", "US") == "1.4155E+10"  # Excel ate the digits


def test_international_style_and_checks():
    assert format_phone("4155552671", "US", "international") == "+1 415-555-2671"
    assert is_valid_phone("+14155552671") and not is_valid_phone("+1415") and not is_valid_phone("4155552671")
    assert phone_region("+442079460958") == "GB"


def test_phone_column_uses_the_country_of_each_row(clean):
    result = clean(["id", "phone", "country"],
                   [["1", "020 7946 0958", "United Kingdom"], ["2", "(415) 555-2671", "USA"], ["3", "12", "US"]],
                   {"phone": {"phone": "intl", "country_column": "country", "invalid": "review"},
                    "country": {"country": "iso2"}})
    table = result["cleaned"].set_index("id")
    assert table.loc["1", "phone"] == "+442079460958" and table.loc["2", "phone"] == "+14155552671"
    assert table.loc["1", "country"] == "GB" and table.loc["2", "country"] == "US"
    assert list(result["review"]["id"]) == ["3"]


# ----------------------------------------------------------------- countries, states, postal codes

@pytest.mark.parametrize("raw, iso2", [("USA", "US"), ("U.S.", "US"), ("United States of America", "US"), ("uk", "GB"),
                                       ("Great Britain", "GB"), ("Deutschland", "DE"), ("Türkiye", "TR"), ("Brasil", "BR"),
                                       ("India", "IN"), ("Mars", ""), ("", "")])
def test_country_names(raw, iso2):
    assert to_iso2(raw) == iso2


def test_country_styles():
    assert format_country("usa", "iso3") == "USA" and format_country("de", "name") == "Germany"
    assert format_country("Mars", "iso2") == "Mars"


def test_states():
    assert format_state("california", "abbr", "US") == "CA" and format_state("ca", "name", "US") == "California"
    assert format_state("ontario", "abbr", "CA") == "ON" and format_state("NSW", "name", "AU") == "New South Wales"
    assert format_state("Bayern", "abbr", "DE") == "Bayern"  # countries without a table are left alone


@pytest.mark.parametrize("raw, country, want", [
    ("sw1a1aa", "GB", "SW1A 1AA"), ("2134", "US", "02134"), ("01067", "DE", "01067"), ("1067", "DE", "01067"),
    ("k1a0b1", "CA", "K1A 0B1"), ("1234ab", "NL", "1234 AB"), ("12345 6789", "US", "12345-6789"),
    ("9616-8490", "US", "09616-8490"), ("123456789", "US", "12345-6789"), ("1000001", "JP", "100-0001"),
    ("00-950", "PL", "00-950"), ("xyz", "ZZ", "xyz"),
])
def test_postal_codes(raw, country, want):
    assert format_postal(raw, country) == want


def test_postal_check():
    assert is_postal("SW1A 1AA", "GB") and not is_postal("ABC", "GB") and is_postal("anything", "ZZ")


# ----------------------------------------------------------------- companies

def test_company_endings_are_written_one_way():
    for raw in ("Acme Industries, Inc.", "ACME INDUSTRIES INC", "acme industries incorporated"):
        assert company_name(raw) == "Acme Industries Inc"
    assert company_name("Müller GmbH") == "Müller GmbH" and company_name("Dupont S.A.") == "Dupont SA"
    assert split_ending("Foo Bar Pty. Ltd.") == ("Foo Bar", "Pty Ltd")


def test_company_capitals():
    assert company_name("BMW Group", keep_caps=["BMW"]) == "BMW Group"
    assert company_name("HP INC") == "HP Inc"
    assert company_name("McKinsey & Company") == "McKinsey & Co"  # mixed case is trusted
    assert company_name("ACME AND SONS LTD") == "Acme and Sons Ltd"


def test_leading_the_is_dropped_only_when_asked():
    assert company_name("The Keystone LLC") == "The Keystone LLC"
    assert company_name("THE KEYSTONE LLC", drop_the=True) == "Keystone LLC" and company_name("Theta Corp", drop_the=True) == "Theta Corp"


def test_company_group_keeps_different_companies_apart():
    rows = {1: "Apex Industries Pvt Ltd", 2: "Apex Industries GmbH", 3: "Apex Industries GmbH", 4: "ACME Inc", 5: "Acme Inc", 6: "Acme Inc"}
    assert consolidate(rows) == {4: "Acme Inc"}


# ----------------------------------------------------------------- names

@pytest.mark.parametrize("raw, want", [
    ("JOHN O'NEIL", "John O'Neil"), ("LUDWIG VAN BEETHOVEN", "Ludwig van Beethoven"), ("MCDONALD", "McDonald"),
    ("Jean-Luc PICARD", "Jean-Luc PICARD"), ("JEAN-LUC", "Jean-Luc"), ("王小明", "王小明"), ("McAllister", "McAllister"),
    ("ana de la cruz", "Ana de la Cruz"), ("HENRY VIII", "Henry VIII"),
])
def test_name_case(raw, want):
    assert name_case(raw) == want


def test_titles_and_job_titles():
    assert strip_honorific("Ms. Bryan") == "Bryan" and strip_honorific("DR NEDDA") == "NEDDA" and strip_honorific("Mr") == "Mr"
    assert job_title_case("HEAD OF IT") == "Head of IT" and job_title_case("vp of sales") == "VP of Sales"
    assert job_title_case("Chief Executive Officer") == "Chief Executive Officer"


# ----------------------------------------------------------------- web, email, numbers

def test_web_addresses():
    assert clean_url("HTTP://WWW.Example.com/Path/?utm_source=x&id=3#top", "clean") == "http://example.com/Path?id=3"
    assert clean_url("www.example.com/", "https") == "https://example.com"
    assert clean_url("http://example.com", "https") == "https://example.com"
    assert clean_url("https://www.example.com/a", "domain") == "example.com"
    assert clean_url("uk.linkedin.com/IN/Jane-Doe-12/", "linkedin") == "https://www.linkedin.com/in/jane-doe-12"
    assert clean_url("not a url", "clean") == "not a url" and not is_url("not a url") and is_url("https://a.io")


def test_email_kinds():
    assert is_role("info@x.com") and is_role("sales.team@x.com") is False and not is_role("jane@x.com")
    assert is_disposable("a@mailinator.com") and is_disposable("a@sub.yopmail.com") and not is_disposable("a@gmail.com")


def test_email_domain_typos_depend_on_how_common_the_domain_is():
    few = ["a@gmial.com", "b@gmail.com"]
    assert domain_fixes(few) == {"gmial.com": "gmail.com"}
    many_typos_real_domain = ["x@hotmail.co"] * 5
    assert domain_fixes(many_typos_real_domain) == {}  # common and the correct domain never appears
    big_file = ["x@hotmail.com"] * 100 + ["y@hotmial.com"] * 6
    assert domain_fixes(big_file) == {"hotmial.com": "hotmail.com"}


def test_commas_and_double_at_are_not_emails(clean):
    result = clean(["id", "email"], [["1", "a@@b.com"], ["2", "a@b,co.uk"], ["3", "a@b.co.uk"]],
                   {"email": {"type": "email", "invalid": "review"}})
    assert list(result["cleaned"]["id"]) == ["3"] and sorted(result["review"]["id"]) == ["1", "2"]


def test_money_suffixes():
    assert read_number_text("$634k") == "634k" and expand_k("634k") == "634000"
    assert expand_k("1.2M") == "1200000" and expand_k("2bn") == "2000000000" and expand_k("12 apples") == "12 apples"


# ----------------------------------------------------------------- whole-file behaviour

LEADS = ["id", "first_name", "last_name", "email", "phone", "company", "country"]


def test_merging_one_person_into_one_record(clean):
    rows = [["1", "Jane", "Doe", "jane@acme.com", "", "Acme Inc", "US"],
            ["2", "JANE", "DOE", "jane@acme.com", "(415) 555-2671", "Acme Incorporated", "USA"],
            ["3", "Jane", "Doe", "other@zeta.com", "+44 20 7946 0958", "Zeta Ltd", "GB"]]
    result = clean(LEADS + ["full_name"], [r + [""] for r in rows], {
        "id": {}, "first_name": {"case": "name"}, "last_name": {"case": "name"},
        "email": {"type": "email", "case": "lower"},
        "phone": {"phone": "intl", "country_column": "country"},
        "company": {"company": True}, "country": {"country": "iso2"}, "full_name": {}},
        derive=[{"type": "concat", "column": "full_name", "from": ["first_name", "last_name"]}],
        duplicate_groups=[{"columns": ["full_name"], "similar": 0.85, "same_any": ["email", "phone"], "action": "merge"}])
    kept = result["cleaned"].set_index("id")
    assert set(kept.index) == {"2", "3"}  # row 1 was folded into row 2, which has more filled cells
    assert kept.loc["2", "phone"] == "+14155552671" and kept.loc["2", "_merged_from"] == "2"
    assert list(result["errors"]["id"]) == ["1"] and "Merged into row" in result["errors"]["_error_reason"].iloc[0]


def test_conflicts_after_a_merge_go_to_review(clean):
    rows = [["1", "Jane", "Doe", "jane@acme.com", "", "Acme Inc", "US"],
            ["2", "Jane", "Doe", "jane@acme.com", "", "Beta Inc", "US"]]
    result = clean(LEADS + ["full_name"], [r + [""] for r in rows], {
        "first_name": {}, "last_name": {}, "email": {"type": "email"}, "company": {"company": True}, "full_name": {}},
        derive=[{"type": "concat", "column": "full_name", "from": ["first_name", "last_name"]}],
        duplicate_groups=[{"columns": ["full_name", "email"], "action": "merge"}])
    assert len(result["review"]) == 1 and "company" in result["review"]["_review_reason"].iloc[0]


def test_merge_ignores_harmless_differences():
    assert _norm("Kaique N.") == _norm("Kaique") and _norm("Ms. Jane") == _norm("jane") and _norm("A") == "a"


def test_role_and_disposable_actions(clean):
    result = clean(["id", "email"], [["1", "info@acme.com"], ["2", "x@mailinator.com"], ["3", "jane@acme.com"]],
                   {"email": {"type": "email", "role_email": "flag", "disposable_email": "review"}})
    assert list(result["review"]["id"]) == ["2"]
    assert "Role-based" in result["cleaned"].set_index("id").loc["1", "_flags"]


def test_wrong_international_settings_are_explained(clean):
    for bad in ({"phone": "intl", "default_country": "Narnia"}, {"country": "iso9"}, {"postal_code": True},
                {"url": "bold"}, {"company": "yes"}, {"role_email": "flag"}, {"phone": "intl", "country_column": "nope"}):
        with pytest.raises(CleanerError):
            clean(["id", "v"], [["1", "x"]], {"v": bad})


def test_profiler_recognises_international_columns():
    import pandas as pd
    df = pd.DataFrame({
        "company": ["Acme Inc", "ACME INCORPORATED"] * 30, "country": ["USA", "United Kingdom", "DE", "France"] * 15,
        "phone": ["+14155552671", "+442079460958", "+4930123456", "+33612339138"] * 15,
        "website": ["www.acme.com", "https://acme.com/?utm_source=x"] * 30,
        "email": ["info@acme.com", "x@mailinator.com", "jane@acme.com"] * 20,
        "zip": ["SW1A 1AA", "10115", "75001"] * 20})
    suggested = suggest_settings(profile_table(df))["columns"]
    assert suggested["country"]["country"] == "iso2" and suggested["phone"]["phone"] == "intl"
    assert suggested["phone"]["country_column"] == "country" and suggested["website"]["url"] == "clean"
    assert suggested["company"]["company"] and suggested["email"]["role_email"] == "flag"
    assert suggested["email"]["disposable_email"] == "review" and suggested["zip"]["postal_code"]


def test_api_exports_the_new_helpers():
    for name in ("format_phone", "format_country", "format_postal", "company_name", "name_case", "clean_url"):
        assert hasattr(cc, name)
