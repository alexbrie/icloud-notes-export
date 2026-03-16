from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .exporter import MarkdownExporter
from .notes_reader import NotesScriptReader
from .preflight import PreflightChecker
from .store_reader import NotesStoreReader
from .util import LOGGER, configure_logging, json_dumps


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="notes-export", description="Export Apple Notes from the local macOS Notes store into Markdown.")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    export_parser = subparsers.add_parser("export", help="Export notes into Markdown files.")
    export_parser.add_argument("--output", required=True, type=Path, help="Destination directory for exported notes.")
    export_parser.add_argument("--dry-run", action="store_true", help="Inspect note counts and metadata coverage without writing files.")
    export_parser.add_argument("--account", help="Only export notes from a specific account name or identifier.")
    export_parser.add_argument("--folder", help="Only export notes from a specific folder path.")
    export_parser.add_argument("--include-locked-metadata", action="store_true", help="Include metadata text in locked-note stubs.")
    export_parser.add_argument("--skip-attachments", action="store_true", help="Do not extract attachment files.")
    export_parser.add_argument("--format", default="markdown", choices=["markdown"], help="Export format.")

    unlock_parser = subparsers.add_parser("unlock-locked", help="Interactively unlock previously tracked locked notes and re-export them.")
    unlock_parser.add_argument("--output", required=True, type=Path, help="Export directory that contains _locked_notes.json.")
    unlock_parser.add_argument("--tracking-file", type=Path, help="Override path to the locked-notes tracking file.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(verbose=args.verbose)

    if args.command == "export":
        return run_export(args)
    if args.command == "unlock-locked":
        return run_unlock_locked(args)
    parser.error(f"Unknown command: {args.command}")
    return 2


def run_export(args: argparse.Namespace) -> int:
    notes_reader = NotesScriptReader()
    store_reader = NotesStoreReader()
    preflight = PreflightChecker(notes_reader, store_reader).run()

    for warning in preflight.warnings:
        LOGGER.warning(warning)
    for error in preflight.errors:
        LOGGER.error(error)

    if not preflight.notes_app_available or not preflight.automation_available:
        return 1

    if args.dry_run:
        result = {
            "preflight": {
                "notes_app_available": preflight.notes_app_available,
                "automation_available": preflight.automation_available,
                "store_accessible": preflight.store_accessible,
                "store_path": preflight.store_path,
                "account_count": preflight.account_count,
                "note_count": preflight.note_count,
                "warnings": preflight.warnings,
                "errors": preflight.errors,
            },
            "summary": {
                "exported_notes": 0,
                "folders": 0,
                "written_files": [],
                "warnings": preflight.warnings,
                "errors": preflight.errors,
                "store_path": preflight.store_path,
                "tag_matches": 0,
            },
        }
        sys.stdout.write(json_dumps(result) + "\n")
        return 0

    notes = notes_reader.fetch_notes()
    if args.account:
        notes = [note for note in notes if note.account == args.account or note.identifier == args.account]
    if args.folder:
        notes = [note for note in notes if note.folder_path == args.folder]

    insights = store_reader.enrich_notes(notes)
    for warning in insights.warnings:
        LOGGER.warning(warning)

    exporter = MarkdownExporter(
        output_dir=args.output,
        notes_reader=notes_reader,
        include_locked_metadata=args.include_locked_metadata,
        skip_attachments=args.skip_attachments,
    )
    summary = exporter.export(notes, dry_run=args.dry_run)
    for warning in summary.warnings:
        LOGGER.warning(warning)
    for error in summary.errors:
        LOGGER.error(error)

    result = {
        "preflight": {
            "notes_app_available": preflight.notes_app_available,
            "automation_available": preflight.automation_available,
            "store_accessible": preflight.store_accessible,
            "store_path": preflight.store_path,
            "account_count": preflight.account_count,
            "note_count": preflight.note_count,
            "warnings": preflight.warnings,
            "errors": preflight.errors,
        },
        "summary": {
            "exported_notes": summary.note_count,
            "folders": summary.folder_count,
            "written_files": [str(record.markdown_path) for record in summary.exported],
            "warnings": summary.warnings + insights.warnings,
            "errors": summary.errors,
            "store_path": insights.path,
            "tag_matches": insights.note_tag_matches,
        },
    }
    sys.stdout.write(json_dumps(result) + "\n")
    return 0


def run_unlock_locked(args: argparse.Namespace) -> int:
    notes_reader = NotesScriptReader()
    tracking_file = args.tracking_file or (args.output / "_locked_notes.json")
    if not tracking_file.exists():
        LOGGER.error("Locked-notes tracking file not found: %s", tracking_file)
        return 1

    locked_notes = json.loads(tracking_file.read_text(encoding="utf-8"))
    exporter = MarkdownExporter(output_dir=args.output, notes_reader=notes_reader, include_locked_metadata=True)
    updated: list[dict[str, object]] = []

    for entry in locked_notes:
        note_id = str(entry["note_id"])
        title = str(entry.get("title") or note_id)
        try:
            note = notes_reader.fetch_note_by_id(note_id, folder_path=entry.get("folder_path"), account=entry.get("account"))
        except Exception as exc:
            entry["status"] = "fetch_failed"
            entry["error"] = str(exc)
            updated.append(entry)
            continue

        if _note_is_locked(note):
            LOGGER.info("Preparing locked note: %s", title)
            try:
                notes_reader.show_note(note_id)
            except Exception as exc:
                entry["status"] = "show_failed"
                entry["error"] = str(exc)
                updated.append(entry)
                continue

            response = input(f'Unlock "{title}" in Notes using Touch ID or your device password, then press Enter to continue. Type "skip" to leave it for later: ').strip().lower()
            if response == "skip":
                entry["status"] = "pending_unlock"
                updated.append(entry)
                continue

            try:
                note = notes_reader.fetch_note_by_id(note_id, folder_path=entry.get("folder_path"), account=entry.get("account"))
            except Exception as exc:
                entry["status"] = "fetch_failed"
                entry["error"] = str(exc)
                updated.append(entry)
                continue

        if _note_is_locked(note):
            entry["status"] = "still_locked"
            updated.append(entry)
            continue

        existing_paths = {}
        if entry.get("markdown_path"):
            existing_paths[note.identifier] = Path(str(entry["markdown_path"]))
        summary = exporter.export([note], dry_run=False, existing_paths=existing_paths)
        entry["status"] = "exported"
        if summary.exported:
            entry["markdown_path"] = str(summary.exported[0].markdown_path)
        updated.append(entry)

    tracking_file.write_text(json.dumps(updated, indent=2, ensure_ascii=False), encoding="utf-8")
    sys.stdout.write(json_dumps({"tracking_file": str(tracking_file), "updated": updated}) + "\n")
    return 0


def _note_is_locked(note) -> bool:
    return bool(note.password_protected and not note.body_html and not note.plaintext)


if __name__ == "__main__":
    raise SystemExit(main())
