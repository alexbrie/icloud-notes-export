from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class Attachment:
    identifier: str
    name: str | None = None
    content_identifier: str | None = None
    url: str | None = None
    shared: bool | None = None
    mime_type: str | None = None
    exported_path: str | None = None
    export_error: str | None = None


@dataclass(slots=True)
class Note:
    identifier: str
    title: str
    body_html: str
    plaintext: str
    created_at: str | None
    updated_at: str | None
    account: str | None
    folder_name: str | None
    folder_path: str | None
    password_protected: bool
    shared: bool
    attachments: list[Attachment] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    extra_flags: dict[str, str | bool | None] = field(default_factory=dict)
    source: str = "apple-notes"


@dataclass(slots=True)
class ExportRecord:
    note_id: str
    markdown_path: Path
    attachment_paths: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PreflightReport:
    notes_app_available: bool
    automation_available: bool
    store_accessible: bool
    store_path: str | None
    account_count: int | None
    note_count: int | None
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ExportSummary:
    note_count: int
    folder_count: int
    exported: list[ExportRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

