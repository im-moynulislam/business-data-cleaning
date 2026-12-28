"""Words and lists shared by the whole program."""

TYPES = ["text", "number", "whole_number", "email", "date"]


NUMBER_TYPES = ("number", "whole_number")


ACTIONS = ["reject", "review", "flag", "ignore"]


CASES = ["keep", "title", "name", "job_title", "lower", "upper"]


COMPARE = ["ignore_case", "exact", "digits_only"]


# "na" is deliberately not here: NA is the country code of Namibia.
# A client's settings can replace this list with "null_words".
DEFAULT_NULL_WORDS = ["n/a", "null", "none", "nan", "-", "#n/a", "<na>",
                      # error values Excel writes into a cell
                      "#ref!", "#value!", "#div/0!", "#name?", "#num!", "#null!"]


EMAIL_PATTERN = r"^[^@\s,;:<>()\[\]\\\"]+@[^@\s,;:<>()\[\]\\\"]+\.[^@\s,;:<>()\[\]\\\"]+$"


ROW, FLAGS, REASON = "_source_row", "_flags", "_error_reason"


REVIEW = "_review_reason"


CHANGE_COLUMNS = ["source_row", "record_id", "column", "old_value", "new_value", "action"]
