from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from notes_export.models import Note
from notes_export.store_reader import NotesStoreReader


class StoreReaderTests(unittest.TestCase):
    def test_store_reader_enriches_tags(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            db_path = tmp_path / "NoteStore.sqlite"
            connection = sqlite3.connect(db_path)
            connection.executescript(
                """
                CREATE TABLE Notes (pk INTEGER PRIMARY KEY, identifier TEXT);
                CREATE TABLE Tags (pk INTEGER PRIMARY KEY, title TEXT);
                CREATE TABLE NoteTagJoin (note INTEGER, tag INTEGER);
                INSERT INTO Notes (pk, identifier) VALUES (1, 'note-1');
                INSERT INTO Tags (pk, title) VALUES (2, 'project-x');
                INSERT INTO NoteTagJoin (note, tag) VALUES (1, 2);
                """
            )
            connection.close()

            reader = NotesStoreReader(notes_home=tmp_path)
            note = Note(
                identifier="note-1",
                title="Test",
                body_html="",
                plaintext="",
                created_at=None,
                updated_at=None,
                account=None,
                folder_name=None,
                folder_path=None,
                password_protected=False,
                shared=False,
            )

            insights = reader.enrich_notes([note])

            self.assertEqual(note.tags, ["project-x"])
            self.assertEqual(insights.note_tag_matches, 1)


if __name__ == "__main__":
    unittest.main()
