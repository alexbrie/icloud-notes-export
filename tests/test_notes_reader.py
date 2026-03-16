from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from notes_export.notes_reader import NotesAutomationError, NotesScriptReader


class FallbackReader(NotesScriptReader):
    def __init__(self) -> None:
        super().__init__()
        self.single_fetches: list[int] = []

    def _applescript_list(self, expression: str) -> list[str]:
        start, end = _extract_range(expression)
        if "body of" in expression and (end - start + 1) > 1:
            raise NotesAutomationError("simulated large batch failure")
        return [self._value_for(expression, index) for index in range(start, end + 1)]

    def _applescript_scalar(self, expression: str) -> str:
        match = re.search(r"note (\d+) of folder id", expression)
        assert match is not None
        index = int(match.group(1))
        self.single_fetches.append(index)
        return self._value_for(expression, index)

    def _value_for(self, expression: str, index: int) -> str:
        if expression.startswith("id of"):
            return f"note-{index}"
        if expression.startswith("name of"):
            return f"Title {index}"
        if expression.startswith("plaintext of"):
            return f"Plain {index}"
        if expression.startswith("body of"):
            return f"<p>Body {index}</p>"
        if expression.startswith("creation date of"):
            return "2026-03-15T00:00:00Z"
        if expression.startswith("modification date of"):
            return "2026-03-15T00:00:00Z"
        if expression.startswith("password protected of"):
            return "false"
        if expression.startswith("shared of"):
            return "false"
        raise AssertionError(f"Unexpected expression: {expression}")


def _extract_range(expression: str) -> tuple[int, int]:
    match = re.search(r"notes (\d+) thru (\d+) of folder id", expression)
    assert match is not None
    return int(match.group(1)), int(match.group(2))


class NotesReaderTests(unittest.TestCase):
    def test_fetch_note_batch_splits_and_falls_back_to_single_notes(self) -> None:
        reader = FallbackReader()

        notes = reader._fetch_note_batch("folder-1", "Folder", "Folder", "iCloud", 1, 4)

        self.assertEqual([note.identifier for note in notes], ["note-1", "note-2", "note-3", "note-4"])
        self.assertEqual(notes[0].body_html, "<p>Body 1</p>")
        self.assertEqual(notes[-1].body_html, "<p>Body 4</p>")


if __name__ == "__main__":
    unittest.main()
