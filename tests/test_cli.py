from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from notes_export import cli
from notes_export.models import Attachment, ExportRecord, ExportSummary, Note, PreflightReport
from notes_export.store_reader import StoreInsights


class FakeNotesReader:
    def fetch_notes(self) -> list[Note]:
        return [
            Note(
                identifier="note-1",
                title="A",
                body_html="<p>A</p>",
                plaintext="A",
                created_at=None,
                updated_at=None,
                account="iCloud",
                folder_name="Inbox",
                folder_path="Inbox",
                password_protected=False,
                shared=False,
                attachments=[Attachment(identifier="att-1", name="doc.txt")],
            )
        ]

    def export_attachment(self, attachment_id: str, destination: Path) -> None:
        destination.write_text("payload", encoding="utf-8")


class FakeStoreReader:
    def enrich_notes(self, notes: list[Note]) -> StoreInsights:
        notes[0].tags = ["tagged"]
        return StoreInsights(path="/tmp/NoteStore.sqlite", warnings=[], note_tag_matches=1)


class FakeLockedNotesReader:
    def __init__(self) -> None:
        self.show_calls: list[str] = []
        self.fetch_calls: list[str] = []

    def fetch_note_by_id(self, note_id: str, folder_path: str | None = None, account: str | None = None) -> Note:
        self.fetch_calls.append(note_id)
        return Note(
            identifier=note_id,
            title="Unlocked Already",
            body_html="<p>Visible</p>",
            plaintext="Visible",
            created_at="2026-03-15T00:00:00Z",
            updated_at="2026-03-15T00:00:00Z",
            account=account,
            folder_name=None,
            folder_path=folder_path,
            password_protected=True,
            shared=False,
        )

    def show_note(self, note_id: str) -> None:
        self.show_calls.append(note_id)


class CLITests(unittest.TestCase):
    def test_run_export_writes_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            stdout = io.StringIO()
            with patch.object(cli, "NotesScriptReader", lambda: FakeNotesReader()), patch.object(cli, "NotesStoreReader", lambda: FakeStoreReader()), patch.object(
                cli.PreflightChecker,
                "run",
                lambda self: PreflightReport(
                    notes_app_available=True,
                    automation_available=True,
                    store_accessible=True,
                    store_path="/tmp/NoteStore.sqlite",
                    account_count=1,
                    note_count=1,
                ),
            ), patch.object(sys, "stdout", stdout):
                exit_code = cli.main(["export", "--output", temp_dir])

        self.assertEqual(exit_code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["summary"]["exported_notes"], 1)
        self.assertEqual(payload["summary"]["tag_matches"], 1)
        self.assertEqual(len(payload["summary"]["written_files"]), 1)

    def test_unlock_locked_skips_prompt_when_note_is_already_readable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            tracking_file = output_dir / "_locked_notes.json"
            original_markdown_path = output_dir / "Private stuff" / "2026-03-15-Unlocked-Already.md"
            tracking_file.write_text(
                json.dumps(
                    [
                        {
                            "note_id": "note-locked-1",
                            "title": "Unlocked Already",
                            "account": "iCloud",
                            "folder_path": "Private stuff",
                            "markdown_path": str(original_markdown_path),
                            "status": "pending_unlock",
                        }
                    ]
                ),
                encoding="utf-8",
            )

            fake_reader = FakeLockedNotesReader()

            class FakeExporter:
                def __init__(self, output_dir: Path, notes_reader, include_locked_metadata: bool = False, skip_attachments: bool = False) -> None:
                    self.output_dir = output_dir

                def export(self, notes: list[Note], dry_run: bool = False, existing_paths: dict[str, Path] | None = None) -> ExportSummary:
                    path = existing_paths[notes[0].identifier]
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("ok", encoding="utf-8")
                    return ExportSummary(
                        note_count=1,
                        folder_count=1,
                        exported=[ExportRecord(note_id=notes[0].identifier, markdown_path=path)],
                    )

            stdout = io.StringIO()
            with patch.object(cli, "NotesScriptReader", lambda: fake_reader), patch.object(cli, "MarkdownExporter", FakeExporter), patch.object(
                sys, "stdout", stdout
            ), patch("builtins.input", side_effect=AssertionError("input should not be called")):
                exit_code = cli.main(["unlock-locked", "--output", str(output_dir)])

            self.assertEqual(exit_code, 0)
            self.assertEqual(fake_reader.show_calls, [])
            self.assertEqual(fake_reader.fetch_calls, ["note-locked-1"])
            self.assertTrue(original_markdown_path.exists())
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["updated"][0]["status"], "exported")
            self.assertEqual(payload["updated"][0]["markdown_path"], str(original_markdown_path))


if __name__ == "__main__":
    unittest.main()
