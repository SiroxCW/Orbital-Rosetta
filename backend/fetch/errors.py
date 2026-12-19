"""Failures of the download commands. The message is one line and never contains the token."""


class FetchFailed(Exception):
    """The command cannot finish. The files it would write are left untouched."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status
