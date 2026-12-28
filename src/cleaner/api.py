"""One place that offers every public name of the program.

The old single file clean_csv.py exported all of these, and app.py, the tests and
client scripts use them like this:   import cleaner.api as cc
"""

from cleaner.checks.fuzzy import normalise, similar_groups, similarity
from cleaner.checks.problems import record_problem
from cleaner.checks.reference import add_reference_checks, apply_reference, load_reference, resolve_reference_path, same_value, with_reference_canonical
from cleaner.checks.row_rules import BINARY_OPERATORS, CHECK_TYPES, eval_formula, parse_formula, run_checks, show_number, text_matches, values_matching
from cleaner.checks.validate import comparison_key, find_invalid, validate_rows
from cleaner.cli import main
from cleaner.columns import detect_type, match_columns
from cleaner.constants import ACTIONS, CASES, CHANGE_COLUMNS, COMPARE, DEFAULT_NULL_WORDS, EMAIL_PATTERN, FLAGS, NUMBER_TYPES, REASON, REVIEW, ROW, TYPES
from cleaner.errors import CleanerError
from cleaner.io.readers import cell_to_text, normalize_header, read_csv_rows, read_excel_rows, read_table
from cleaner.io.merge import read_and_stack, stack_tables
from cleaner.io.writers import new_run_folder, write_excel_report
from cleaner.pipeline import clean_file
from cleaner.profile import profile_table, suggest_settings, write_profile
from cleaner.reports.inventory import IN_WORDS, OUT_WORDS, _date, _number, add_inventory_checks, build_inventory, fill_missing_skus, find_outliers, inventory_names, inventory_rules_table, with_number_columns
from cleaner.reports.sales import add_sales_summary, build_orders_report
from cleaner.results import build_results
from cleaner.rules.changes import merge_changes
from cleaner.rules.column_rules import apply_column_rules, clean_cells
from cleaner.rules.dates import DATE_FORMATS, TIME_12, TIME_24, TIME_AT_END, excel_serial_to_date, is_standard_date, split_time, standard_date
from cleaner.rules.date_order import resolve_date_orders
from cleaner.rules.derive import derive_columns, derived_names, find_place
from cleaner.rules.email import apply_email_domains
from cleaner.rules.company import company_name, consolidate, split_ending
from cleaner.rules.email_kinds import domain_fixes, is_disposable, is_role
from cleaner.rules.geo import format_country, format_postal, format_state, is_postal, to_iso2
from cleaner.rules.intl_phone import format_phone, is_valid_phone, phone_region
from cleaner.rules.names import job_title_case, name_case, strip_honorific
from cleaner.rules.web import clean_url, is_url
from cleaner.checks.merge import merge_duplicate_rows
from cleaner.rules.ids import format_id, id_regex
from cleaner.rules.numbers import BANGLA_DIGITS, CURRENCY, GROUPED_NUMBER, ONES, TENS, drop_zero_fraction, expand_k, number_from_words, read_number_text, round_half_up, strip_units
from cleaner.rules.percent import PERCENT, apply_percent
from cleaner.rules.phone import BD_PHONE, bd_phone
from cleaner.rules.unicode import tidy_unicode
from cleaner.rules.spelling import _words, apply_canonical, closest_key, lev, spelling_key
from cleaner.settings.builtin import BUILT_IN
from cleaner.settings.load import list_clients, load_client, safe_client_name, save_client
from cleaner.settings.validate import INV_CHOICES, INV_COLUMN_KEYS, ORDER_COLUMN_KEYS, check_inventory_settings, check_order_column_settings, check_order_settings, check_orders_report_settings, check_settings, settings_warnings
from cleaner import paths

__all__ = [
    "company_name",
    "consolidate",
    "split_ending",
    "domain_fixes",
    "is_disposable",
    "is_role",
    "format_country",
    "format_postal",
    "format_state",
    "is_postal",
    "to_iso2",
    "format_phone",
    "is_valid_phone",
    "phone_region",
    "job_title_case",
    "name_case",
    "strip_honorific",
    "clean_url",
    "is_url",
    "merge_duplicate_rows",
    "normalise",
    "similar_groups",
    "similarity",
    "read_and_stack",
    "stack_tables",
    "profile_table",
    "suggest_settings",
    "write_profile",
    "resolve_date_orders",
    "derive_columns",
    "derived_names",
    "find_place",
    "tidy_unicode",
    "settings_warnings",
    "ACTIONS",
    "BANGLA_DIGITS",
    "BD_PHONE",
    "BINARY_OPERATORS",
    "BUILT_IN",
    "CASES",
    "CHANGE_COLUMNS",
    "CHECK_TYPES",
    "COMPARE",
    "CURRENCY",
    "CleanerError",
    "DATE_FORMATS",
    "DEFAULT_NULL_WORDS",
    "EMAIL_PATTERN",
    "FLAGS",
    "GROUPED_NUMBER",
    "INV_CHOICES",
    "INV_COLUMN_KEYS",
    "IN_WORDS",
    "NUMBER_TYPES",
    "ONES",
    "ORDER_COLUMN_KEYS",
    "OUT_WORDS",
    "PERCENT",
    "REASON",
    "REVIEW",
    "ROW",
    "TENS",
    "TIME_12",
    "TIME_24",
    "TIME_AT_END",
    "TYPES",
    "_date",
    "_number",
    "_words",
    "add_inventory_checks",
    "add_reference_checks",
    "add_sales_summary",
    "apply_canonical",
    "apply_column_rules",
    "apply_email_domains",
    "apply_percent",
    "apply_reference",
    "bd_phone",
    "build_inventory",
    "build_orders_report",
    "build_results",
    "cell_to_text",
    "check_inventory_settings",
    "check_order_column_settings",
    "check_order_settings",
    "check_orders_report_settings",
    "check_settings",
    "clean_cells",
    "clean_file",
    "closest_key",
    "comparison_key",
    "detect_type",
    "drop_zero_fraction",
    "eval_formula",
    "excel_serial_to_date",
    "expand_k",
    "fill_missing_skus",
    "find_invalid",
    "find_outliers",
    "format_id",
    "id_regex",
    "inventory_names",
    "inventory_rules_table",
    "is_standard_date",
    "lev",
    "list_clients",
    "load_client",
    "load_reference",
    "main",
    "match_columns",
    "merge_changes",
    "new_run_folder",
    "normalize_header",
    "number_from_words",
    "parse_formula",
    "read_csv_rows",
    "read_excel_rows",
    "read_number_text",
    "read_table",
    "record_problem",
    "resolve_reference_path",
    "round_half_up",
    "run_checks",
    "safe_client_name",
    "same_value",
    "save_client",
    "show_number",
    "spelling_key",
    "split_time",
    "standard_date",
    "strip_units",
    "text_matches",
    "validate_rows",
    "values_matching",
    "with_number_columns",
    "with_reference_canonical",
    "write_excel_report",
    "paths",
]
