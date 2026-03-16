from __future__ import annotations

import base64
import mimetypes
import re
from html.parser import HTMLParser
from pathlib import Path

from .util import ensure_directory


class _HTMLToMarkdownParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.link_stack: list[str | None] = []
        self.list_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = dict(attrs)
        if tag in {"p", "div"}:
            if self.parts and not self.parts[-1].endswith("\n\n"):
                self.parts.append("\n\n")
        elif tag in {"br"}:
            self.parts.append("\n")
        elif tag in {"strong", "b"}:
            self.parts.append("**")
        elif tag in {"em", "i"}:
            self.parts.append("*")
        elif tag == "code":
            self.parts.append("`")
        elif tag in {"ul", "ol"}:
            self.list_depth += 1
            if self.parts and not self.parts[-1].endswith("\n"):
                self.parts.append("\n")
        elif tag == "li":
            self.parts.append("  " * max(self.list_depth - 1, 0) + "- ")
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = int(tag[1])
            self.parts.append("\n" + "#" * level + " ")
        elif tag == "a":
            self.parts.append("[")
            self.link_stack.append(attrs_map.get("href"))
        elif tag == "img":
            src = attrs_map.get("src") or ""
            alt = attrs_map.get("alt") or attrs_map.get("title") or "image"
            self.parts.append(f"![{alt}]({src})")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"strong", "b"}:
            self.parts.append("**")
        elif tag in {"em", "i"}:
            self.parts.append("*")
        elif tag == "code":
            self.parts.append("`")
        elif tag in {"ul", "ol"}:
            self.list_depth = max(0, self.list_depth - 1)
            self.parts.append("\n")
        elif tag == "li":
            self.parts.append("\n")
        elif tag == "a":
            href = self.link_stack.pop() if self.link_stack else None
            self.parts.append(f"]({href})" if href else "]")
        elif tag in {"p", "div"}:
            self.parts.append("\n\n")
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def markdown(self) -> str:
        text = "".join(self.parts)
        lines = [line.rstrip() for line in text.splitlines()]
        collapsed: list[str] = []
        blank_count = 0
        for line in lines:
            if line.strip():
                blank_count = 0
                collapsed.append(line)
            else:
                blank_count += 1
                if blank_count <= 2:
                    collapsed.append("")
        return "\n".join(collapsed).strip() + "\n"


def html_to_markdown(html: str, plaintext: str | None = None) -> str:
    html = (html or "").strip()
    if not html:
        return (plaintext or "").strip() + ("\n" if plaintext else "")
    parser = _HTMLToMarkdownParser()
    parser.feed(html)
    markdown = parser.markdown()
    return markdown if markdown.strip() else (plaintext or "").strip() + ("\n" if plaintext else "")


DATA_URI_RE = re.compile(
    r'(?P<prefix><(?P<tag>img|source)\b[^>]*?\bsrc=")(?P<data>data:(?P<mime>[^;"]+);base64,(?P<payload>[^"]+))(?P<suffix>"[^>]*>)',
    re.IGNORECASE,
)


def extract_embedded_assets(html: str, note_dir: Path, note_basename: str) -> tuple[str, list[dict[str, object]]]:
    if not html:
        return html, []

    if not DATA_URI_RE.search(html):
        return html, []

    ensure_directory(note_dir)
    assets: list[dict[str, object]] = []
    counter = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal counter
        counter += 1
        mime_type = match.group("mime").lower()
        payload = match.group("payload")
        extension = mimetypes.guess_extension(mime_type) or _fallback_extension(mime_type)
        filename = f"{note_basename}-{counter:03d}{extension}"
        asset_path = note_dir / filename
        asset_bytes = base64.b64decode(payload)
        asset_path.write_bytes(asset_bytes)
        assets.append(
            {
                "identifier": f"embedded-{counter:03d}",
                "name": filename,
                "content_identifier": None,
                "url": None,
                "shared": False,
                "mime_type": mime_type,
                "exported_path": filename,
                "export_error": None,
            }
        )
        return f'{match.group("prefix")}{filename}{match.group("suffix")}'

    rewritten = DATA_URI_RE.sub(replace, html)
    return rewritten, assets


def _fallback_extension(mime_type: str) -> str:
    if mime_type == "image/jpg":
        return ".jpg"
    if mime_type == "image/heic":
        return ".heic"
    if mime_type == "audio/x-m4a":
        return ".m4a"
    if mime_type == "video/quicktime":
        return ".mov"
    return ".bin"
