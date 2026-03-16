from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path

from .markdown import extract_embedded_assets, html_to_markdown
from .models import ExportRecord, ExportSummary, Note
from .util import collision_suffix, dump_yaml, ensure_directory, note_date_prefix, slugify, utc_now_iso


class MarkdownExporter:
    def __init__(self, output_dir: Path, notes_reader, include_locked_metadata: bool = False, skip_attachments: bool = False) -> None:
        self.output_dir = output_dir
        self.notes_reader = notes_reader
        self.include_locked_metadata = include_locked_metadata
        self.skip_attachments = skip_attachments
        self._used_paths: set[Path] = set()

    def export(self, notes: list[Note], dry_run: bool = False, existing_paths: dict[str, Path] | None = None) -> ExportSummary:
        exported: list[ExportRecord] = []
        warnings: list[str] = []
        folders = {note.folder_path or "" for note in notes}

        if dry_run:
            return ExportSummary(note_count=len(notes), folder_count=len(folders), warnings=warnings)

        ensure_directory(self.output_dir)
        existing_paths = existing_paths or {}
        for note in notes:
            record = self._export_note(note, existing_paths.get(note.identifier))
            exported.append(record)
            warnings.extend(record.warnings)
        self._write_locked_notes_tracking(exported, notes)
        return ExportSummary(note_count=len(notes), folder_count=len(folders), exported=exported, warnings=warnings)

    def _export_note(self, note: Note, existing_markdown_path: Path | None = None) -> ExportRecord:
        if existing_markdown_path:
            markdown_path = existing_markdown_path
            safe_folder = markdown_path.parent
            basename = markdown_path.stem
        else:
            safe_folder = self.output_dir / self._folder_path(note.folder_path)
            ensure_directory(safe_folder)
            basename = self._basename_for_note(note, safe_folder)
            markdown_path = safe_folder / f"{basename}.md"
        ensure_directory(safe_folder)
        warnings: list[str] = []

        rewritten_html = note.body_html
        attachment_entries: list[dict[str, object]] = [asdict(attachment) for attachment in note.attachments]
        if not self.skip_attachments:
            rewritten_html, embedded_assets = extract_embedded_assets(note.body_html, safe_folder, basename)
            attachment_entries.extend(embedded_assets)

        frontmatter = {
            "note_id": note.identifier,
            "title": note.title,
            "created_at": note.created_at,
            "updated_at": note.updated_at,
            "account": note.account,
            "folder_path": note.folder_path,
            "tags": note.tags,
            "password_protected": note.password_protected,
            "shared": note.shared,
            "source": note.source,
            "exported_at": utc_now_iso(),
            "attachments": attachment_entries,
            "extra_flags": note.extra_flags,
        }

        markdown_body = self._render_body(note, attachment_entries, rewritten_html)
        markdown_path.write_text(f"---\n{dump_yaml(frontmatter)}\n---\n\n{markdown_body}", encoding="utf-8")
        attachment_paths = []
        for attachment in attachment_entries:
            exported_path = attachment.get("exported_path")
            if exported_path:
                attachment_paths.append((markdown_path.parent / exported_path).resolve())
        return ExportRecord(note_id=note.identifier, markdown_path=markdown_path, attachment_paths=attachment_paths, warnings=warnings)

    def _render_body(self, note: Note, attachment_entries: list[dict[str, object]], body_html: str) -> str:
        if note.password_protected and not note.body_html and not note.plaintext:
            lines = ["[Locked note content unavailable]\n"]
            if self.include_locked_metadata:
                lines.append(f"Title: {note.title}\n")
                if note.folder_path:
                    lines.append(f"Folder: {note.folder_path}\n")
            return "\n".join(lines)

        body = html_to_markdown(body_html, note.plaintext)
        for attachment in attachment_entries:
            exported_path = attachment.get("exported_path")
            name = attachment.get("name") or attachment.get("identifier") or "attachment"
            if str(attachment.get("identifier", "")).startswith("embedded-"):
                continue
            placeholder = f"\n\n[Attachment: {name}]"
            if exported_path and not str(exported_path).startswith("../_assets/") and not str(exported_path).startswith("_assets/"):
                placeholder += f"({exported_path})"
            elif attachment.get("export_error"):
                placeholder += f" - export failed: {attachment['export_error']}"
            body += placeholder
        return body if body.endswith("\n") else body + "\n"

    def _folder_path(self, folder_path: str | None) -> Path:
        if not folder_path:
            return Path("_root")
        parts = [segment for segment in folder_path.split("/") if segment]
        return Path(*parts) if parts else Path("_root")

    def _basename_for_note(self, note: Note, safe_folder: Path) -> str:
        prefix = note_date_prefix(note.created_at or note.updated_at)
        base = f"{prefix}-{slugify(note.title, fallback='untitled')}"
        candidate = safe_folder / f"{base}.md"
        if candidate not in self._used_paths and not candidate.exists():
            self._used_paths.add(candidate)
            return base
        with_suffix = f"{base}--{collision_suffix(note.identifier)}"
        candidate = safe_folder / f"{with_suffix}.md"
        self._used_paths.add(candidate)
        return with_suffix

    def _write_locked_notes_tracking(self, exported: list[ExportRecord], notes: list[Note]) -> None:
        records = []
        paths = {record.note_id: record.markdown_path for record in exported}
        for note in notes:
            if note.password_protected and not note.body_html and not note.plaintext:
                records.append(
                    {
                        "note_id": note.identifier,
                        "title": note.title,
                        "account": note.account,
                        "folder_path": note.folder_path,
                        "markdown_path": str(paths.get(note.identifier, "")),
                        "status": "pending_unlock",
                    }
                )
        tracking_path = self.output_dir / "_locked_notes.json"
        tracking_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
