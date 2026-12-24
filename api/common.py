"""Shared by the API modules."""

from __future__ import annotations

from typing import Any

from flask import request

from core.errors import NikkoParseError


def body() -> dict[str, Any]:
    """The JSON object sent with this request."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise NikkoParseError("The request has to be a JSON object.")
    return data


def text(data: dict[str, Any], key: str) -> str:
    """A piece of text that has to be in the request."""
    value = data.get(key)
    if not isinstance(value, str):
        raise NikkoParseError(f"{key} is missing.")
    return value
