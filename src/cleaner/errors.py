"""The one error type whose message is meant to be read by the user."""


class CleanerError(Exception):
    """A problem the user should read. No traceback needed."""
