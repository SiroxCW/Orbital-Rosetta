"""Failures of the download commands. The message is one line and never contains the token."""


class FetchFailed(Exception):
    """The command cannot finish. The files it would write are left untouched."""
