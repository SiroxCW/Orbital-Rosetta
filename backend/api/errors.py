"""The one error the API raises on purpose."""


class ApiError(Exception):
    """Ends a request with an answer in the shape of contracts/examples/api/error.json."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
