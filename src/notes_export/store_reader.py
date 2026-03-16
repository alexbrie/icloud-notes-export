from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .models import Note


@dataclass(slots=True)
class StoreInsights:
    path: str | None
    warnings: list[str]
    note_tag_matches: int = 0


class NotesStoreReader:
    def __init__(self, notes_home: Path | None = None) -> None:
        self.notes_home = notes_home or Path.home() / "Library" / "Group Containers" / "group.com.apple.notes"

    def discover_store(self) -> Path | None:
        candidates = [
            self.notes_home / "NoteStore.sqlite",
            self.notes_home / "NoteStore" / "NoteStore.sqlite",
            self.notes_home / "NoteStore.sqlite-wal",
        ]
        for candidate in candidates:
            actual = candidate if candidate.name != "NoteStore.sqlite-wal" else candidate.with_name("NoteStore.sqlite")
            if actual.exists():
                return actual
        try:
            for candidate in self.notes_home.rglob("NoteStore.sqlite"):
                return candidate
        except (PermissionError, OSError):
            return None
        return None

    def is_accessible(self) -> tuple[bool, str | None]:
        store = self.discover_store()
        if not store:
            return False, None
        try:
            self._connect(store).close()
            return True, str(store)
        except sqlite3.Error:
            return False, str(store)
        except PermissionError:
            return False, str(store)

    def enrich_notes(self, notes: list[Note]) -> StoreInsights:
        store = self.discover_store()
        if not store:
            return StoreInsights(path=None, warnings=["Local Notes store not found; skipping metadata enrichment."])
        try:
            connection = self._connect(store)
        except PermissionError:
            return StoreInsights(path=str(store), warnings=["Local Notes store is not readable. Grant Full Disk Access to enable metadata enrichment."])
        except sqlite3.Error as exc:
            return StoreInsights(path=str(store), warnings=[f"Failed to open Notes store: {exc}"])

        try:
            tag_map = self._extract_tags(connection)
        finally:
            connection.close()

        matched = 0
        for note in notes:
            tags = sorted(tag_map.get(note.identifier, set()))
            if tags:
                note.tags = tags
                matched += 1

        warnings: list[str] = []
        if not tag_map:
            warnings.append("No note tags were recovered from the local Notes store.")
        return StoreInsights(path=str(store), warnings=warnings, note_tag_matches=matched)

    def _connect(self, path: Path) -> sqlite3.Connection:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True)

    def _extract_tags(self, connection: sqlite3.Connection) -> dict[str, set[str]]:
        tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        table_columns = {table: self._table_columns(connection, table) for table in tables}

        note_table = self._find_table_with_columns(table_columns, must_have=("identifier",))
        tag_table = self._find_table_with_columns(table_columns, must_have=("title",), preferred_name="tag")
        join_table = self._find_join_table(table_columns)
        if not (note_table and tag_table and join_table):
            return {}

        note_id_col = self._pick_column(table_columns[note_table], "identifier")
        note_pk_col = self._pick_primary_key(connection, note_table)
        tag_pk_col = self._pick_primary_key(connection, tag_table)
        tag_name_col = self._pick_column(table_columns[tag_table], "title", "name")
        join_note_col = self._pick_column(table_columns[join_table], note_table.lower(), "note")
        join_tag_col = self._pick_column(table_columns[join_table], tag_table.lower(), "tag")

        if not all([note_id_col, note_pk_col, tag_pk_col, tag_name_col, join_note_col, join_tag_col]):
            return {}

        query = (
            f'SELECT n."{note_id_col}", t."{tag_name_col}" '
            f'FROM "{note_table}" n '
            f'JOIN "{join_table}" j ON n."{note_pk_col}" = j."{join_note_col}" '
            f'JOIN "{tag_table}" t ON t."{tag_pk_col}" = j."{join_tag_col}" '
            f'WHERE n."{note_id_col}" IS NOT NULL AND t."{tag_name_col}" IS NOT NULL'
        )
        tag_map: dict[str, set[str]] = {}
        try:
            for note_id, tag_name in connection.execute(query):
                tag_map.setdefault(str(note_id), set()).add(str(tag_name))
        except sqlite3.Error:
            return {}
        return tag_map

    def _table_columns(self, connection: sqlite3.Connection, table: str) -> list[str]:
        return [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]

    def _find_table_with_columns(
        self,
        table_columns: dict[str, list[str]],
        must_have: tuple[str, ...],
        preferred_name: str | None = None,
    ) -> str | None:
        matches: list[str] = []
        for table, columns in table_columns.items():
            normalized_columns = [column.lower() for column in columns]
            if all(any(token in column for column in normalized_columns) for token in must_have):
                matches.append(table)
        if preferred_name:
            for table in matches:
                if preferred_name in table.lower():
                    return table
        return matches[0] if matches else None

    def _find_join_table(self, table_columns: dict[str, list[str]]) -> str | None:
        for table, columns in table_columns.items():
            lower = [column.lower() for column in columns]
            if len(columns) >= 2 and any("tag" in column for column in lower) and any("note" in column or "iccloudsyncingobject" in column for column in lower):
                return table
        for table in table_columns:
            if "tag" in table.lower() and "join" in table.lower():
                return table
        return None

    def _pick_column(self, columns: list[str], *tokens: str) -> str | None:
        lower = {column.lower(): column for column in columns}
        for token in tokens:
            for key, original in lower.items():
                if token in key:
                    return original
        return None

    def _pick_primary_key(self, connection: sqlite3.Connection, table: str) -> str | None:
        for row in connection.execute(f'PRAGMA table_info("{table}")'):
            if row[5]:
                return row[1]
        columns = self._table_columns(connection, table)
        return columns[0] if columns else None

