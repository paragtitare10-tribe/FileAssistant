"""Filesystem operations used directly or exposed to the LLM as callable tools.

Use ``read_file``, ``list_files``, ``write_file``, and ``search_in_file`` from
Python to inspect and manage supported files. Each operation returns structured
data so callers can handle results and errors consistently.
"""

from __future__ import annotations

import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree


_WORD_NAMESPACE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_CONTEXT_CHARS = 50


def _file_metadata(path: Path) -> dict[str, Any]:
    """Build consistent metadata for a file returned by public operations."""
    stat = path.stat()
    return {
        "name": path.name,
        "path": str(path),
        "extension": path.suffix,
        "size_bytes": stat.st_size,
        "modified_at": datetime.fromtimestamp(
            stat.st_mtime, tz=timezone.utc
        ).isoformat(),
    }


def _read_docx(path: Path) -> str:
    """Extract paragraph text from a DOCX archive using the standard library."""
    with zipfile.ZipFile(path) as document:
        xml_content = document.read("word/document.xml")

    root = ElementTree.fromstring(xml_content)
    paragraphs: list[str] = []
    for paragraph in root.iter(f"{_WORD_NAMESPACE}p"):
        parts: list[str] = []
        for node in paragraph.iter():
            if node.tag == f"{_WORD_NAMESPACE}t":
                parts.append(node.text or "")
            elif node.tag == f"{_WORD_NAMESPACE}tab":
                parts.append("\t")
            elif node.tag in (
                f"{_WORD_NAMESPACE}br",
                f"{_WORD_NAMESPACE}cr",
            ):
                parts.append("\n")
        paragraphs.append("".join(parts))
    return "\n".join(paragraphs)


def _read_pdf(path: Path) -> str:
    """Extract text from a PDF; ``pypdf`` is required for this format."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDF files are not supported.")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except PdfReadError as error:
        raise ValueError(f"Unable to parse PDF: {error}") from error


def read_file(filepath: str) -> dict[str, Any]:
    """Read TXT, PDF, or DOCX text; return ``success``, content, and metadata.

    Example: ``read_file("resumes/candidate.pdf")``. Failures are returned as
    ``{"success": False, "error": "..."}`` rather than raised.
    """
    path = Path(filepath)
    try:
        suffix = path.suffix.casefold()
        if suffix == ".txt":
            content = path.read_text(encoding="utf-8")
        elif suffix == ".pdf":
            content = _read_pdf(path)
        elif suffix == ".docx":
            content = _read_docx(path)
        else:
            return {
                "success": False,
                "error": f"Unsupported file type: {path.suffix or '(none)'}",
            }
        return {
            "success": True,
            "content": content,
            "metadata": _file_metadata(path),
        }
    except (OSError, UnicodeError, ValueError, zipfile.BadZipFile,
            KeyError, ElementTree.ParseError, ImportError) as error:
        return {"success": False, "error": str(error)}


def list_files(
    directory: str, extension: str | None = None
) -> list[dict[str, Any]]:
    """List files and metadata; optionally filter by extension (such as ``.pdf``).

    Example: ``list_files("resumes", ".pdf")``.
    """
    path = Path(directory)
    normalized_extension = None
    if extension:
        normalized_extension = extension.casefold()
        if not normalized_extension.startswith("."):
            normalized_extension = f".{normalized_extension}"

    try:
        entries = sorted(path.iterdir(), key=lambda entry: entry.name.casefold())
    except OSError as error:
        return [{"success": False, "error": str(error)}]

    files: list[dict[str, Any]] = []
    for entry in entries:
        if not entry.is_file():
            continue
        if normalized_extension and entry.suffix.casefold() != normalized_extension:
            continue
        try:
            files.append(_file_metadata(entry))
        except OSError as error:
            files.append(
                {"success": False, "name": entry.name, "error": str(error)}
            )
    return files


def write_file(filepath: str, content: str) -> dict[str, Any]:
    """Write UTF-8 text and create missing parent directories.

    Returns a success flag and metadata, or a structured error on failure.
    """
    path = Path(filepath)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return {"success": True, "metadata": _file_metadata(path)}
    except (OSError, UnicodeError) as error:
        return {"success": False, "error": str(error)}


def search_in_file(filepath: str, keyword: str) -> dict[str, Any]:
    """Find case-insensitive matches with offsets and surrounding context.

    Reads TXT, PDF, or DOCX using ``read_file`` and returns the match count and
    match details for use in search results or LLM responses.
    """
    if not keyword:
        return {"success": False, "error": "Keyword must not be empty."}

    result = read_file(filepath)
    if not result["success"]:
        return result

    content = result["content"]
    matches = []
    for match in re.finditer(re.escape(keyword), content, flags=re.IGNORECASE):
        start, end = match.span()
        context_start = max(0, start - _CONTEXT_CHARS)
        context_end = min(len(content), end + _CONTEXT_CHARS)
        matches.append(
            {
                "match": match.group(),
                "start": start,
                "end": end,
                "context": content[context_start:context_end],
            }
        )
    return {
        "success": True,
        "keyword": keyword,
        "count": len(matches),
        "matches": matches,
        "metadata": result["metadata"],
    }
