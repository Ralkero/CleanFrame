"""Errors whose text is written for the person using the app, not for a developer."""

from __future__ import annotations


class CleanFrameError(Exception):
    """Something went wrong that the user can be told about directly.

    ``hint`` says what they can do next.
    """

    details: dict = {}  # noqa: RUF012  More for the window, as plain data. Never changed in place.

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.hint = hint

    def full_text(self) -> str:
        return f"{self}\n\n{self.hint}" if self.hint else str(self)


class MediaError(CleanFrameError):
    """The video cannot be opened, decoded or written."""


class ModelUnavailable(CleanFrameError):
    """A backend cannot run: not installed, or its requirements are missing."""


class OutOfMemory(CleanFrameError):
    """The device ran out of memory; the pipeline may retry with less work at once."""


class Cancelled(Exception):
    """The user stopped the job. Not an error."""
