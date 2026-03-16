# notes-export

`notes-export` is a local macOS CLI that exports Apple Notes content already synced to your Mac into Markdown files with YAML frontmatter.

## Features

- Reads notes through the Notes app scripting interface
- Falls back to smaller fetch ranges when Apple Notes rejects large body batches
- Exports one Markdown file per note with date-first filenames
- Preserves folder hierarchy
- Exports embedded media next to the note file
- Tracks locked notes and supports interactive unlock/re-export
- Enriches metadata from the local Notes store when possible
- Supports dry runs and structured warnings

## Requirements

- macOS with Notes.app
- Notes synced locally from iCloud or another configured Notes account
- Automation permission for Terminal or the invoking app to control Notes
- Full Disk Access if you want local store enrichment

## Install

```bash
python3 -m pip install -e .
```

## Usage

```bash
notes-export export --output ./exports
notes-export export --output ./exports --dry-run
notes-export unlock-locked --output ./exports
```

`export`:
- Crawls Notes folder-by-folder
- Writes Markdown files like `2024-08-20-Note-Title.md`
- Writes embedded images/media beside the note, for example `2024-08-20-Note-Title-001.png`
- Writes `_locked_notes.json` for notes whose contents still require manual unlock

`unlock-locked`:
- Re-checks each tracked locked note first
- Exports immediately if the note is already readable
- Otherwise shows the note in Notes and asks you to unlock it with Touch ID or your Mac password
- Replaces the original locked-note stub file instead of creating a duplicate

## Output

Each note is exported as a Markdown file with YAML frontmatter:

```yaml
---
note_id: "note-id"
title: "Title"
created_at: "2026-03-15T12:00:00Z"
updated_at: "2026-03-15T12:30:00Z"
account: "iCloud"
folder_path: "Work/Projects"
tags:
  - example
password_protected: false
shared: false
source: "apple-notes"
exported_at: "2026-03-15T20:00:00Z"
attachments: []
extra_flags: {}
---
```

Embedded media is now stored beside the note, not in a shared `_assets/` folder. Example layout:

```text
exports/
  Private stuff/
    Ganduri Private/
      2024-08-20-Anne.md
      2024-08-20-Anne-001.png
```

## Notes

- Apple does not provide a public iCloud Notes API for this use case. This tool exports from the locally synced Notes data on your Mac.
- Tags and other extra metadata depend on Apple private storage internals and may not be available on every macOS release.
- Locked notes export a stub plus tracking metadata until you run `unlock-locked`.
- Full Disk Access is still needed for local Notes-store enrichment such as tags.
- Some non-inline attachment types are still limited by what the Notes scripting interface exposes.

## Verification

The local test suite can be run with:

```bash
python3 -m unittest discover -s tests -v
```
