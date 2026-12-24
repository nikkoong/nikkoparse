"""Running LiteParse, the command-line program that reads PDFs.

Text is taken straight from the PDF when it has any. Only pages with none, such
as scans, go through OCR, which is slower and needs language data that LiteParse
downloads the first time it is used.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from core.errors import NikkoParseError

logger = logging.getLogger(__name__)

TEXT_TIMEOUT = 120
OCR_TIMEOUT = 600
DPI = 144
ROOT = Path(__file__).resolve().parent.parent


class ParseError(NikkoParseError):
    """This PDF could not be read. The message says why."""


NOT_INSTALLED = "LiteParse is not installed. Run ./setup.sh, then start nikkoParse again."
WOULD_NOT_START = "LiteParse would not start. Run ./setup.sh again."


def command() -> str | None:
    """Path of the ``lit`` program: the one setup.sh installed here, or any on the PATH."""
    local = ROOT / "node_modules" / ".bin" / "lit"
    return str(local) if local.exists() else shutil.which("lit")


def version() -> str | None:
    """LiteParse's version, or None if it is not installed or does not run."""
    lit = command()
    if not lit:
        return None
    try:
        result = subprocess.run([lit, "--version"], check=False, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def parse_pdf(pdf: Path, password: str | None = None) -> dict[str, Any]:
    """Read a PDF.

    Raises:
        ParseError: It could not be read, or has no text even after OCR.
    """
    data = _run(pdf, password, ocr=False)
    if all(_has_text(p) for p in _pages(data)):
        return data
    try:
        scanned = _run(pdf, password, ocr=True)
    except ParseError:
        # Some pages were readable without OCR: better those than nothing
        if any(_has_text(p) for p in _pages(data)):
            return data
        raise
    if not any(_has_text(p) for p in _pages(scanned)):
        raise ParseError("No text was found on any page.")
    return scanned


def _run(pdf: Path, password: str | None, ocr: bool) -> dict[str, Any]:
    lit = command()
    if not lit:
        raise NikkoParseError(NOT_INSTALLED)
    out = pdf.with_suffix(".json")
    args = [lit, "parse", str(pdf), "--format", "json", "-o", str(out), "--quiet"]
    args += ["--ocr-language", os.environ.get("NIKKOPARSE_OCR_LANGUAGE", "eng")] if ocr else ["--no-ocr"]
    if password:
        args += ["--password", password]
    try:
        result = subprocess.run(
            args, check=False, capture_output=True, text=True, timeout=OCR_TIMEOUT if ocr else TEXT_TIMEOUT
        )
    except subprocess.TimeoutExpired as e:
        raise ParseError("This took too long to read.") from e
    except OSError as e:
        raise NikkoParseError(WOULD_NOT_START) from e
    if result.returncode != 0:
        logger.warning("LiteParse: %s", result.stderr.strip()[-500:])
        raise ParseError(_explain(result.stderr))
    try:
        data = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ParseError("LiteParse did not return anything readable.") from e
    return data if isinstance(data, dict) else {"text": str(data)}


def page_image(pdf: Path, page: int, dpi: int = DPI) -> bytes:
    """A picture of one page, as PNG. Pages count from 1.

    Raises:
        ParseError: The page could not be drawn, or does not exist.
    """
    images = _screenshot(pdf, str(page), dpi, None)
    if page not in images:
        raise ParseError("That page does not exist.")
    return images[page]


def page_images(pdf: Path, last: int, password: str | None = None, dpi: int = DPI) -> dict[int, bytes]:
    """Pictures of pages 1 to ``last``, as PNG, by page number.

    Raises:
        ParseError: The pages could not be drawn.
    """
    return _screenshot(pdf, f"1-{last}", dpi, password)


def _screenshot(pdf: Path, pages: str, dpi: int, password: str | None) -> dict[int, bytes]:
    lit = command()
    if not lit:
        raise NikkoParseError(NOT_INSTALLED)
    with tempfile.TemporaryDirectory(prefix="nikkoparse-") as out:
        args = [lit, "screenshot", str(pdf), "-o", out, "--target-pages", pages, "--dpi", str(dpi), "--quiet"]
        if password:
            args += ["--password", password]
        try:
            result = subprocess.run(args, check=False, capture_output=True, text=True, timeout=TEXT_TIMEOUT)
        except subprocess.TimeoutExpired as e:
            raise ParseError("This took too long to draw.") from e
        except OSError as e:
            raise NikkoParseError(WOULD_NOT_START) from e
        if result.returncode != 0:
            logger.warning("LiteParse: %s", result.stderr.strip()[-500:])
            raise ParseError(_explain(result.stderr))
        return {int(p.stem.rsplit("_", 1)[1]): p.read_bytes() for p in Path(out).glob("page_*.png")}


def _explain(stderr: str) -> str:
    text = stderr.lower()
    if "password" in text or "encrypt" in text:
        return "This PDF needs a password."
    if "traineddata" in text or "tessdata" in text:
        return (
            "This is a scan, and the data for reading scans could not be downloaded. "
            "Connect to the internet once and try again."
        )
    if "invalid pdf" in text or "corrupt" in text:
        return "This file is damaged, or is not really a PDF."
    return "LiteParse could not read this PDF."


def _pages(data: dict[str, Any]) -> list[Any]:
    pages = data.get("pages")
    return pages if isinstance(pages, list) and pages else [data]


def _has_text(page: Any) -> bool:
    return isinstance(page, dict) and len("".join(str(page.get("text") or "").split())) >= 3


def text_of(data: Any) -> str:
    """The text in a LiteParse result, from this version or an older one."""
    if isinstance(data, str):
        return data
    if not isinstance(data, dict):
        return ""
    if isinstance(data.get("text"), str):
        return data["text"]
    for key, joiner in (("pages", "\n"), ("items", " ")):
        parts = data.get(key)
        if isinstance(parts, list):
            return joiner.join(str(p["text"]) for p in parts if isinstance(p, dict) and p.get("text"))
    return ""
