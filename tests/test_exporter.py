from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from notes_export.exporter import MarkdownExporter
from notes_export.models import Attachment, Note


class FakeNotesReader:
    def __init__(self) -> None:
        self.exports: list[tuple[str, Path]] = []

    def export_attachment(self, attachment_id: str, destination: Path) -> None:
        destination.write_text(f"attachment:{attachment_id}", encoding="utf-8")
        self.exports.append((attachment_id, destination))


class ExporterTests(unittest.TestCase):
    def test_export_note_to_markdown(self) -> None:
        tmp_path = Path(self.id().replace(".", "_"))
        if tmp_path.exists():
            for path in sorted(tmp_path.rglob("*"), reverse=True):
                if path.is_file():
                    path.unlink()
                else:
                    path.rmdir()
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: _cleanup(tmp_path))

        note = Note(
            identifier="note-1234567890",
            title="Example Note",
            body_html="<h1>Hello</h1><p>World</p>",
            plaintext="Hello\nWorld",
            created_at="2026-03-15T00:00:00Z",
            updated_at="2026-03-15T01:00:00Z",
            account="iCloud",
            folder_name="Projects",
            folder_path="Work/Projects",
            password_protected=False,
            shared=True,
            attachments=[Attachment(identifier="att-1", name="image.png")],
            tags=["alpha", "beta"],
            extra_flags={"pinned": True},
        )
        exporter = MarkdownExporter(output_dir=tmp_path, notes_reader=FakeNotesReader())

        summary = exporter.export([note])

        self.assertEqual(summary.note_count, 1)
        exported = summary.exported[0]
        contents = exported.markdown_path.read_text(encoding="utf-8")
        self.assertIn('title: "Example Note"', contents)
        self.assertIn('folder_path: "Work/Projects"', contents)
        self.assertIn("tags:", contents)
        self.assertIn("Hello", contents)
        self.assertIn("[Attachment: image.png]", contents)
        self.assertFalse((tmp_path / "_assets").exists())

    def test_embedded_assets_are_written_next_to_note(self) -> None:
        tmp_path = Path(self.id().replace(".", "_"))
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: _cleanup(tmp_path))

        note = Note(
            identifier="note-inline-1",
            title="Inline Image",
            body_html='<div><img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a5n8AAAAASUVORK5CYII=" /></div>',
            plaintext="",
            created_at="2026-03-15T00:00:00Z",
            updated_at="2026-03-15T01:00:00Z",
            account="iCloud",
            folder_name="Projects",
            folder_path="Work/Projects",
            password_protected=False,
            shared=False,
        )
        exporter = MarkdownExporter(output_dir=tmp_path, notes_reader=FakeNotesReader())

        summary = exporter.export([note])

        exported = summary.exported[0]
        note_dir = exported.markdown_path.parent
        asset_name = f"{exported.markdown_path.stem}-001.png"
        asset = note_dir / asset_name
        contents = exported.markdown_path.read_text(encoding="utf-8")
        self.assertTrue(asset.exists())
        self.assertIn(f"![image]({asset_name})", contents)
        self.assertIn(f'exported_path: "{asset_name}"', contents)

    def test_locked_note_without_content_exports_stub(self) -> None:
        tmp_path = Path(self.id().replace(".", "_"))
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: _cleanup(tmp_path))

        note = Note(
            identifier="locked-1",
            title="Locked",
            body_html="",
            plaintext="",
            created_at=None,
            updated_at=None,
            account="iCloud",
            folder_name=None,
            folder_path=None,
            password_protected=True,
            shared=False,
        )
        exporter = MarkdownExporter(output_dir=tmp_path, notes_reader=FakeNotesReader(), include_locked_metadata=True)

        summary = exporter.export([note])

        contents = summary.exported[0].markdown_path.read_text(encoding="utf-8")
        self.assertIn("[Locked note content unavailable]", contents)
        self.assertIn("Title: Locked", contents)


def _cleanup(path: Path) -> None:
    if not path.exists():
        return
    for child in sorted(path.rglob("*"), reverse=True):
        if child.is_file():
            child.unlink()
        else:
            child.rmdir()
    path.rmdir()


if __name__ == "__main__":
    unittest.main()
