from __future__ import annotations

import json
import logging
import re
import hashlib
from datetime import UTC, datetime
from pathlib import Path


LOGGER = logging.getLogger("notes_export")


def configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format="%(levelname)s %(message)s")


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def slugify(value: str, fallback: str = "note") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip("-._")
    return cleaned or fallback


def unique_note_basename(title: str, note_id: str) -> str:
    slug = slugify(title, fallback="untitled")
    suffix = slugify(note_id, fallback="note")[:12]
    return f"{slug}-{suffix}" if suffix else slug


def note_date_prefix(value: str | None) -> str:
    parsed = parse_date(value)
    if parsed and parsed.tzinfo is not None:
        parsed = parsed.astimezone()
    return parsed.strftime("%Y-%m-%d") if parsed else "undated"


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip().replace("\u202f", " ").replace("\xa0", " ")
    if not text:
        return None
    try:
        if text.endswith("Z") or "T" in text:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        pass
    patterns = [
        "%A, %B %d, %Y at %I:%M:%S %p",
        "%A, %B %d, %Y at %I:%M:%S%p",
        "%B %d, %Y at %I:%M:%S %p",
    ]
    for pattern in patterns:
        try:
            return datetime.strptime(text, pattern)
        except ValueError:
            continue
    return None


def collision_suffix(note_id: str) -> str:
    return hashlib.sha1(note_id.encode("utf-8")).hexdigest()[:8]


def ensure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def yaml_scalar(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def dump_yaml(data: dict[str, object], indent: int = 0) -> str:
    lines: list[str] = []
    prefix = " " * indent
    for key, value in data.items():
        if isinstance(value, dict):
            lines.append(f"{prefix}{key}:")
            if value:
                lines.append(dump_yaml(value, indent + 2))
            else:
                lines.append(f"{prefix}  {{}}")
        elif isinstance(value, list):
            lines.append(f"{prefix}{key}:")
            if value:
                for item in value:
                    if isinstance(item, dict):
                        lines.append(f"{prefix}  -")
                        lines.append(dump_yaml(item, indent + 4))
                    else:
                        lines.append(f"{prefix}  - {yaml_scalar(item)}")
            else:
                lines.append(f"{prefix}  []")
        else:
            lines.append(f"{prefix}{key}: {yaml_scalar(value)}")
    return "\n".join(lines)


def json_dumps(data: object) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True)
