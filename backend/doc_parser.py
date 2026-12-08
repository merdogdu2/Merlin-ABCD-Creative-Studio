"""Lightweight parser for agency brief documents (.docx, .txt, .md) and PDF helper."""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


def extract_text_from_docx_bytes(content: bytes) -> str:
    """Extract paragraphs and table cells from a .docx file using stdlib zipfile + XML."""
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    blocks: list[str] = []
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        root = ET.fromstring(zf.read("word/document.xml"))
        for p in root.findall(".//w:p", ns):
            texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
            line = "".join(texts).strip()
            if line:
                blocks.append(line)
    return "\n".join(blocks)


def extract_text_from_file(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".docx":
        return extract_text_from_docx_bytes(path.read_bytes())
    if ext in (".txt", ".md", ".csv"):
        return path.read_text(encoding="utf-8", errors="replace")
    return ""
