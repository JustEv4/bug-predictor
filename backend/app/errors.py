from __future__ import annotations


class APIError(Exception):
    """Expected, safe-to-display API failure."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
