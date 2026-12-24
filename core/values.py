"""Kinds of value: recognising them, matching them, and tidying them for export."""

from __future__ import annotations

from datetime import date

import regex as re

VALUE_TYPES = {
    "text": "Text",
    "money": "Money",
    "number": "Number",
    "percent": "Percent",
    "date": "Date",
    "date_range": "Date range",
}

# 1,234.56  1.234,56  1234.5  12
_NUMBER = r"\d{1,3}(?:[,.'’]\d{3})+(?:[.,]\d{1,2})?(?!\d)|\d+(?:[.,]\d{1,6})?"
_SYMBOL = r"(?:US|CA|AU)?[$€£¥]"
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
# OCR can leave wide gaps inside a written date, so spaces are \s+ throughout.
# A date never starts inside a number: "$412.81 August 31, 2025" is not "81 August 31".
_DATE = (
    r"(?<!\d)(?<!\d[.,])"
    r"(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.](?:\d{4}|\d{2})"
    rf"|{_MONTH}[^\S\n]+\d{{1,2}}(?:st|nd|rd|th)?,?[^\S\n]+\d{{4}}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?(?:[^\S\n]+|-){_MONTH}(?:[^\S\n]+|-)(?:\d{{4}}|\d{{2}}))"
)

PATTERNS = {
    "money": rf"(?:[-(][^\S\n]?)?{_SYMBOL}?[^\S\n]?-?(?:{_NUMBER})[)-]?(?:[^\S\n]?(?:CR|DR|[$€£¥]))?",
    "number": rf"-?(?:{_NUMBER})",
    "percent": rf"-?(?:{_NUMBER})[^\S\n]?%",
    "date": _DATE,
    "date_range": rf"{_DATE}[^\S\n]*(?:-|–|—|to|through|until)[^\S\n]*{_DATE}",
    # One word with a digit in it, such as an account or invoice number
    "code": r"(?=[A-Z/#.*_-]*\d)[A-Z0-9#*](?:[\w/#.*-]*[\w*])?",
    # Everything up to a gap between columns, or the end of the line
    "text": r"[^\s:](?:[^\n]*?\S)?(?=[^\S\n]{2,}|[^\S\n]*$)",
}
_BEFORE = {"money": r"(?<![\w.,/-])", "number": r"(?<![\w.,/$€£¥-])", "percent": r"(?<![\w.,])"}
_AFTER = {
    "money": r"(?![\w%]|[.,/-]\d)",
    "number": r"(?![\w%]|[.,/-]\d)",
    "date": r"(?!\w)",
    "date_range": r"(?!\w)",
    "code": r"(?!\w)",
}

# Each kind ready to run: these are asked about every word of every document
WHOLE = {kind: re.compile(pattern, re.IGNORECASE | re.MULTILINE) for kind, pattern in PATTERNS.items()}


def value_pattern(kind: str) -> str:
    """A pattern with one group that matches a whole value of this kind."""
    return f"{_BEFORE.get(kind, '')}({PATTERNS[kind]}){_AFTER.get(kind, '')}"


def _is(kind: str, value: str) -> bool:
    return WHOLE[kind].fullmatch(value) is not None


def detect_type(value: str) -> str:
    """The value type that best describes some text."""
    text = value.strip()
    for kind in ("date_range", "date", "percent"):
        if _is(kind, text):
            return kind
    if _is("money", text) and re.search(rf"{_SYMBOL}|\d[.,]\d\d\b[)-]?$", text):
        return "money"
    # Leading zeros, or a long run of digits, make it a reference and not an amount
    if _is("number", text) and not re.match(r"0\d|\d{7,}$", text):
        return "number"
    return "text"


def kinds_for(value: str, value_type: str) -> list[str]:
    """Patterns to try for a value, the tightest first."""
    if value_type != "text":
        return [value_type] if _is(value_type, value) else []
    kinds = ["text"] if _is("text", value) else []
    return ["code", *kinds] if _is("code", value) else kinds


def parse_number(value: str) -> float | None:
    """Read an amount written the way documents write them, or None."""
    match = re.search(_NUMBER, value)
    if not match:
        return None
    digits = match.group().replace("'", "").replace("’", "")
    comma, dot = digits.rfind(","), digits.rfind(".")
    if comma >= 0 and dot >= 0:
        decimal = "," if comma > dot else "."
    elif comma >= 0:
        decimal = "," if len(digits) - comma - 1 != 3 else ""
    else:
        decimal = "." if digits.count(".") == 1 else ""
    whole, _, fraction = digits.rpartition(decimal) if decimal else (digits, "", "")
    if not decimal:
        whole, fraction = digits, ""
    number = float(re.sub(r"[.,]", "", whole) + "." + (fraction or "0"))
    before, after = value[: match.start()], value[match.end() :]
    negative = "-" in before or "(" in before or re.match(r"\s?(-|CR\b)", after, re.IGNORECASE)
    return -number if negative else number


_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def day_first(values: list[str]) -> bool | None:
    """Whether dates like 03/04/2026 put the day first, judging by the column.

    Returns:
        None if nothing in the column settles it.
    """
    votes = set()
    for value in values:
        for a, b in re.findall(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.]\d{2,4}(?!\d)", value):
            if int(a) > 12 >= int(b):
                votes.add(True)
            elif int(b) > 12 >= int(a):
                votes.add(False)
    return votes.pop() if len(votes) == 1 else None


def parse_date(value: str, days_first: bool | None) -> str | None:
    """A date as YYYY-MM-DD, or None if it is not clear which day it means."""
    text = value.strip()
    try:
        if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        if m := re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})", text):
            a, b = int(m[1]), int(m[2])
            if days_first is None and a != b:
                return None
            day, month = (a, b) if days_first else (b, a)
            return date(_year(m[3]), month, day).isoformat()
        name = re.search(r"[a-z]{3,}", text, re.IGNORECASE)
        numbers = re.findall(r"\d+", text)
        if name and len(numbers) == 2 and name.group().lower()[:3] in _MONTHS:
            month = _MONTHS.index(name.group().lower()[:3]) + 1
            return date(_year(numbers[1]), month, int(numbers[0])).isoformat()
    except ValueError:
        pass
    return None


def _year(text: str) -> int:
    year = int(text)
    return year if year > 99 else year + (2000 if year < 70 else 1900)


def tidy(value: str, value_type: str, days_first: bool | None = None) -> str:
    """A value ready for a spreadsheet, or as it was if it cannot be read safely."""
    if value_type in ("money", "number", "percent"):
        number = parse_number(value)
        if number is None:
            return value
        text = f"{number:.6f}".rstrip("0").rstrip(".")
        return f"{number:.2f}" if value_type == "money" and len(text.partition(".")[2]) < 2 else text
    if value_type == "date":
        return parse_date(value, days_first) or value
    return " ".join(value.split())
