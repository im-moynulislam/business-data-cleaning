"""Keep cell values out of the reader errors that reach the screen."""

import contextlib

from cleaner.errors import CleanerError

# The reader lists cells of the header row after these words (a file without column names).
SHOWS_CELLS = ("Columns in the file:", "more than once:")


@contextlib.contextmanager
def no_cell_values(what):
    """Replace a reader error that would print cells of the file `what`."""
    try:
        yield
    except CleanerError as error:
        if not any(mark in str(error) for mark in SHOWS_CELLS):
            raise
        raise CleanerError(
            f"Could not read the {what}. Check that the column names are in its first row "
            "and that none is repeated."
        ) from None
