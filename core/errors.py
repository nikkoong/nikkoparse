"""Errors whose message is written for the person using the app."""

from __future__ import annotations


class NikkoParseError(Exception):
    """Something the user can understand and act on."""

    status = 400


class NotFoundError(NikkoParseError):
    """The project, document or field is not there."""

    status = 404


class UnreadableDataError(NikkoParseError):
    """A file on disk exists but cannot be read, so nothing may overwrite it."""

    status = 500


class PatternError(NikkoParseError):
    """A pattern is invalid, or takes too long to run."""
