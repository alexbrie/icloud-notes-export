from __future__ import annotations

from pathlib import Path

from .models import PreflightReport
from .notes_reader import NotesAutomationError, NotesScriptReader
from .store_reader import NotesStoreReader


class PreflightChecker:
    def __init__(self, notes_reader: NotesScriptReader, store_reader: NotesStoreReader) -> None:
        self.notes_reader = notes_reader
        self.store_reader = store_reader

    def run(self) -> PreflightReport:
        warnings: list[str] = []
        errors: list[str] = []

        notes_app_path = Path("/System/Applications/Notes.app")
        notes_app_available = notes_app_path.exists()
        if not notes_app_available:
            errors.append("Notes.app is not available on this Mac.")

        automation_available = False
        account_count: int | None = None
        note_count: int | None = None
        if notes_app_available:
            try:
                summary = self.notes_reader.fetch_summary()
                automation_available = True
                account_count = summary["accounts"]
                note_count = summary["notes"]
                if account_count == 0:
                    warnings.append("No Notes accounts were found. Make sure Notes is configured and synced locally.")
                if note_count == 0:
                    warnings.append("No notes were found through Notes automation.")
            except NotesAutomationError as exc:
                errors.append(f"Notes automation is unavailable: {exc}")

        store_accessible, store_path = self.store_reader.is_accessible()
        if store_path and not store_accessible:
            warnings.append("Local Notes store exists but could not be opened. Full Disk Access may be required.")
        if not store_path:
            warnings.append("Local Notes store was not found. Metadata enrichment may be unavailable.")

        return PreflightReport(
            notes_app_available=notes_app_available,
            automation_available=automation_available,
            store_accessible=store_accessible,
            store_path=store_path,
            account_count=account_count,
            note_count=note_count,
            warnings=warnings,
            errors=errors,
        )

