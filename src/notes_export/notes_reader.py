from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from .models import Attachment, Note
from .util import LOGGER


class NotesAutomationError(RuntimeError):
    pass


class NotesScriptReader:
    ITEM_DELIMITER = chr(31)

    def __init__(self, osascript_bin: str = "osascript", timeout_seconds: int = 120, batch_size: int = 100) -> None:
        self.osascript_bin = osascript_bin
        self.timeout_seconds = timeout_seconds
        self.batch_size = batch_size

    def fetch_notes(self) -> list[Note]:
        folder_records = self._fetch_folders()
        notes: list[Note] = []
        total_folders = len(folder_records)
        for folder_index, folder in enumerate(folder_records, start=1):
            folder_name = str(folder.get("name") or "")
            folder_path = str(folder.get("path") or folder_name)
            folder_id = str(folder["id"])
            account_name = folder.get("account")
            note_count = self._count_notes_in_folder(folder_id)
            LOGGER.info("Reading folder %s/%s: %s (%s notes)", folder_index, total_folders, folder_path, note_count)
            for start in range(1, note_count + 1, self.batch_size):
                end = min(start + self.batch_size - 1, note_count)
                LOGGER.info("Fetching notes %s-%s of %s from %s", start, end, note_count, folder_path)
                notes.extend(self._fetch_note_batch(folder_id, folder_name, folder_path, account_name, start, end))
        return notes

    def fetch_summary(self) -> dict[str, int]:
        payload = self._run_jxa(self._summary_script())
        return {
            "accounts": int(payload.get("accounts", 0)),
            "notes": int(payload.get("notes", 0)),
            "folders": int(payload.get("folders", 0)),
        }

    def export_attachment(self, attachment_id: str, destination: Path) -> None:
        script = self._attachment_export_script(attachment_id, destination)
        self._run_applescript(script)

    def fetch_note_by_id(self, note_id: str, folder_path: str | None = None, account: str | None = None) -> Note:
        note_id_literal = json.dumps(note_id)
        script = f"""
const Notes = Application('/System/Applications/Notes.app');
function safeCall(fn, fallback) {{
  try {{ return fn(); }} catch (error) {{ return fallback; }}
}}
function toIso(value) {{
  if (!value) return null;
  try {{ return new Date(value).toISOString(); }} catch (error) {{ return null; }}
}}
const note = Notes.notes.byId({note_id_literal});
const result = {{
  id: safeCall(() => note.id(), null),
  title: safeCall(() => note.name(), "Untitled"),
  bodyHtml: safeCall(() => note.body(), ""),
  plaintext: safeCall(() => note.plaintext(), ""),
  createdAt: toIso(safeCall(() => note.creationDate(), null)),
  updatedAt: toIso(safeCall(() => note.modificationDate(), null)),
  passwordProtected: safeCall(() => note.passwordProtected(), false),
  shared: safeCall(() => note.shared(), false),
}};
JSON.stringify(result);
"""
        payload = self._run_jxa(script)
        return Note(
            identifier=payload["id"],
            title=payload.get("title") or "Untitled",
            body_html=payload.get("bodyHtml") or "",
            plaintext=payload.get("plaintext") or "",
            created_at=payload.get("createdAt"),
            updated_at=payload.get("updatedAt"),
            account=account,
            folder_name=None,
            folder_path=folder_path,
            password_protected=bool(payload.get("passwordProtected")),
            shared=bool(payload.get("shared")),
            attachments=self.fetch_attachments_for_note(note_id),
        )

    def show_note(self, note_id: str) -> None:
        escaped_note_id = note_id.replace('"', '\\"')
        self._run_applescript(f'tell application "Notes" to show note id "{escaped_note_id}"')

    def _fetch_note_batch(
        self,
        folder_id: str,
        folder_name: str,
        folder_path: str,
        account_name: str | None,
        start: int,
        end: int,
    ) -> list[Note]:
        try:
            return self._fetch_note_batch_once(folder_id, folder_name, folder_path, account_name, start, end)
        except NotesAutomationError as exc:
            if start >= end:
                LOGGER.warning(
                    "Falling back to single-note fetch for %s note %s after Apple Notes error: %s",
                    folder_path,
                    start,
                    exc,
                )
                return [self.fetch_note_by_id_in_folder(folder_id, folder_name, folder_path, account_name, start)]

            midpoint = (start + end) // 2
            LOGGER.warning(
                "Splitting Notes fetch for %s range %s-%s after Apple Notes error: %s",
                folder_path,
                start,
                end,
                exc,
            )
            left = self._fetch_note_batch(folder_id, folder_name, folder_path, account_name, start, midpoint)
            right = self._fetch_note_batch(folder_id, folder_name, folder_path, account_name, midpoint + 1, end)
            return left + right

    def _fetch_note_batch_once(
        self,
        folder_id: str,
        folder_name: str,
        folder_path: str,
        account_name: str | None,
        start: int,
        end: int,
    ) -> list[Note]:
        spec = f'notes {start} thru {end} of folder id "{folder_id}"'
        ids = self._applescript_list(f"id of {spec}")
        titles = self._applescript_list(f"name of {spec}")
        plaintexts = self._applescript_list(f"plaintext of {spec}")
        html_bodies = self._applescript_list(f"body of {spec}")
        created_at = self._applescript_list(f"creation date of {spec}")
        updated_at = self._applescript_list(f"modification date of {spec}")
        password_protected = self._applescript_list(f"password protected of {spec}")
        shared = self._applescript_list(f"shared of {spec}")

        batch_notes: list[Note] = []
        for index, note_id in enumerate(ids):
            if not note_id:
                continue
            batch_notes.append(
                Note(
                    identifier=note_id,
                    title=titles[index] if index < len(titles) and titles[index] else "Untitled",
                    body_html=html_bodies[index] if index < len(html_bodies) else "",
                    plaintext=plaintexts[index] if index < len(plaintexts) else "",
                    created_at=created_at[index] if index < len(created_at) else None,
                    updated_at=updated_at[index] if index < len(updated_at) else None,
                    account=account_name,
                    folder_name=folder_name,
                    folder_path=folder_path,
                    password_protected=self._as_bool(password_protected[index] if index < len(password_protected) else None),
                    shared=self._as_bool(shared[index] if index < len(shared) else None),
                )
            )
        return batch_notes

    def fetch_note_by_id_in_folder(
        self,
        folder_id: str,
        folder_name: str,
        folder_path: str,
        account_name: str | None,
        index: int,
    ) -> Note:
        escaped_folder_id = folder_id.replace('"', '\\"')
        spec = f'note {index} of folder id "{escaped_folder_id}"'
        note_id = self._applescript_scalar(f"id of {spec}")
        title = self._applescript_scalar(f"name of {spec}") or "Untitled"
        plaintext = self._applescript_scalar(f"plaintext of {spec}")
        body_html = self._applescript_scalar(f"body of {spec}")
        created_at = self._applescript_scalar(f"creation date of {spec}")
        updated_at = self._applescript_scalar(f"modification date of {spec}")
        password_protected = self._applescript_scalar(f"password protected of {spec}")
        shared = self._applescript_scalar(f"shared of {spec}")
        return Note(
            identifier=note_id,
            title=title,
            body_html=body_html,
            plaintext=plaintext,
            created_at=created_at or None,
            updated_at=updated_at or None,
            account=account_name,
            folder_name=folder_name,
            folder_path=folder_path,
            password_protected=self._as_bool(password_protected),
            shared=self._as_bool(shared),
        )

    def fetch_attachments_for_note(self, note_id: str) -> list[Attachment]:
        note_id_literal = json.dumps(note_id)
        script = f"""
const Notes = Application('/System/Applications/Notes.app');
function safeCall(fn, fallback) {{
  try {{ return fn(); }} catch (error) {{ return fallback; }}
}}
const note = Notes.notes.byId({note_id_literal});
const attachments = safeCall(() => note.attachments().map(att => ({{
  id: safeCall(() => att.id(), null),
  name: safeCall(() => att.name(), null),
  contentIdentifier: safeCall(() => att.contentIdentifier(), null),
  url: safeCall(() => att.URL(), null),
  shared: safeCall(() => att.shared(), null),
}})).filter(att => att.id), []);
JSON.stringify({{ attachments: attachments }});
"""
        try:
            payload = self._run_jxa(script)
        except NotesAutomationError as exc:
            LOGGER.warning("Skipping attachments for note %s: %s", note_id, exc)
            return []
        return [
            Attachment(
                identifier=item.get("id", ""),
                name=item.get("name"),
                content_identifier=item.get("contentIdentifier"),
                url=item.get("url"),
                shared=item.get("shared"),
            )
            for item in payload.get("attachments", [])
            if item.get("id")
        ]

    def _count_notes_in_folder(self, folder_id: str) -> int:
        escaped_folder_id = folder_id.replace('"', '\\"')
        output = self._run_applescript(
            f'tell application "Notes" to return (count of notes of folder id "{escaped_folder_id}" as text)'
        )
        return int(output.strip() or "0")

    def _fetch_folders(self) -> list[dict[str, object]]:
        payload = self._run_jxa(self._folders_script())
        deduped: dict[str, dict[str, object]] = {}
        for folder in payload.get("folders", []):
            folder_id = folder.get("id")
            if not folder_id:
                continue
            existing = deduped.get(folder_id)
            if existing is None or len(str(folder.get("path") or "")) > len(str(existing.get("path") or "")):
                deduped[folder_id] = folder
        return list(deduped.values())

    def _applescript_list(self, expression: str) -> list[str]:
        script = f"""
set oldDelims to AppleScript's text item delimiters
set AppleScript's text item delimiters to (ASCII character 31)
tell application "Notes"
  set noteValues to {expression}
end tell
set outputText to noteValues as text
set AppleScript's text item delimiters to oldDelims
return outputText
"""
        output = self._run_applescript(script)
        if output == "":
            return []
        return output.split(self.ITEM_DELIMITER)

    def _applescript_scalar(self, expression: str) -> str:
        script = f"""
tell application "Notes"
  set noteValue to {expression}
end tell
return noteValue as text
"""
        return self._run_applescript(script).strip()

    @staticmethod
    def _as_bool(value: str | None) -> bool:
        return str(value).strip().lower() == "true"

    def _run_jxa(self, source: str) -> dict[str, object]:
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as handle:
            handle.write(source)
            temp_path = handle.name
        try:
            try:
                result = subprocess.run(
                    [self.osascript_bin, "-l", "JavaScript", temp_path],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=self.timeout_seconds,
                )
            except subprocess.TimeoutExpired as exc:
                raise NotesAutomationError(
                    "Timed out while waiting for Notes automation. Open Notes.app, allow Automation access if prompted, "
                    "then retry. If you have a very large notes library, rerun with --verbose to confirm progress."
                ) from exc
        finally:
            Path(temp_path).unlink(missing_ok=True)
        if result.returncode != 0:
            raise NotesAutomationError(result.stderr.strip() or result.stdout.strip() or "JXA execution failed")
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise NotesAutomationError(f"Unexpected JXA output: {result.stdout!r}") from exc

    def _run_applescript(self, source: str) -> str:
        try:
            result = subprocess.run(
                [self.osascript_bin, "-"],
                input=source,
                capture_output=True,
                text=True,
                check=False,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise NotesAutomationError("Timed out while exporting an attachment from Notes.") from exc
        if result.returncode != 0:
            raise NotesAutomationError(result.stderr.strip() or result.stdout.strip() or "AppleScript execution failed")
        return result.stdout

    @staticmethod
    def _export_script() -> str:
        return r"""
const Notes = Application('/System/Applications/Notes.app');
Notes.includeStandardAdditions = true;

function safeCall(fn, fallback) {
  try { return fn(); } catch (error) { return fallback; }
}

function toIso(value) {
  if (!value) return null;
  try { return new Date(value).toISOString(); } catch (error) { return null; }
}

function noteRecord(note, accountName, folderPath, folderName) {
  const attachments = safeCall(() => note.attachments().map(att => ({
    id: safeCall(() => att.id(), null),
    name: safeCall(() => att.name(), null),
    contentIdentifier: safeCall(() => att.contentIdentifier(), null),
    url: safeCall(() => att.URL(), null),
    shared: safeCall(() => att.shared(), null),
  })).filter(Boolean), []);
  return {
    id: safeCall(() => note.id(), null),
    title: safeCall(() => note.name(), "Untitled"),
    bodyHtml: safeCall(() => note.body(), ""),
    plaintext: safeCall(() => note.plaintext(), ""),
    createdAt: toIso(safeCall(() => note.creationDate(), null)),
    updatedAt: toIso(safeCall(() => note.modificationDate(), null)),
    passwordProtected: safeCall(() => note.passwordProtected(), false),
    shared: safeCall(() => note.shared(), false),
    account: accountName,
    folderName: folderName,
    folderPath: folderPath,
    attachments: attachments,
  };
}

function visitFolder(folder, accountName, parentPath, notesOut, folderCounter) {
  const folderName = safeCall(() => folder.name(), null);
  const folderPath = parentPath ? parentPath + "/" + folderName : folderName;
  folderCounter.count += 1;
  safeCall(() => folder.notes(), []).forEach(note => {
    const record = noteRecord(note, accountName, folderPath, folderName);
    if (record.id) notesOut.push(record);
  });
  safeCall(() => folder.folders(), []).forEach(child => visitFolder(child, accountName, folderPath, notesOut, folderCounter));
}

const notes = [];
const folderCounter = { count: 0 };
safeCall(() => Notes.accounts(), []).forEach(account => {
  const accountName = safeCall(() => account.name(), null);
  safeCall(() => account.folders(), []).forEach(folder => visitFolder(folder, accountName, "", notes, folderCounter));
});

JSON.stringify({ notes: notes, folders: folderCounter.count, accounts: safeCall(() => Notes.accounts().length, 0) });
"""

    @staticmethod
    def _summary_script() -> str:
        return r"""
const Notes = Application('/System/Applications/Notes.app');

function safeCall(fn, fallback) {
  try { return fn(); } catch (error) { return fallback; }
}

function countFolders(folders) {
  let total = 0;
  folders.forEach(folder => {
    total += 1;
    total += countFolders(safeCall(() => folder.folders(), []));
  });
  return total;
}

const accounts = safeCall(() => Notes.accounts(), []);
let noteCount = 0;
const folders = accounts.reduce((sum, account) => {
  const accountFolders = safeCall(() => account.folders(), []);
  function countNotesInFolders(folders) {
    let total = 0;
    folders.forEach(folder => {
      total += safeCall(() => folder.notes().length, 0);
      total += countNotesInFolders(safeCall(() => folder.folders(), []));
    });
    return total;
  }
  noteCount += countNotesInFolders(accountFolders);
  return sum + countFolders(accountFolders);
}, 0);
JSON.stringify({ accounts: accounts.length, notes: noteCount, folders: folders });
"""

    @staticmethod
    def _folders_script() -> str:
        return r"""
const Notes = Application('/System/Applications/Notes.app');

function safeCall(fn, fallback) {
  try { return fn(); } catch (error) { return fallback; }
}

function walk(container, accountName, prefix, out) {
  safeCall(() => container.folders(), []).forEach(folder => {
    const folderName = safeCall(() => folder.name(), null);
    const folderPath = prefix ? prefix + "/" + folderName : folderName;
    out.push({
      id: safeCall(() => folder.id(), null),
      name: folderName,
      path: folderPath,
      account: accountName,
      shared: safeCall(() => folder.shared(), false),
    });
    walk(folder, accountName, folderPath, out);
  });
}

const folders = [];
safeCall(() => Notes.accounts(), []).forEach(account => {
  const accountName = safeCall(() => account.name(), null);
  walk(account, accountName, "", folders);
});
JSON.stringify({ folders: folders });
"""

    @staticmethod
    def _attachment_export_script(attachment_id: str, destination: Path) -> str:
        destination_str = str(destination).replace('"', '\\"')
        attachment_id = attachment_id.replace('"', '\\"')
        return (
            'tell application "Notes" to '
            f'save attachment id "{attachment_id}" in POSIX file "{destination_str}"'
        )
