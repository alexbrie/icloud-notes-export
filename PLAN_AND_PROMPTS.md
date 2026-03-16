# Plan And Prompts

This file summarizes the implementation plan for `notes-export` and captures the key prompts that drove the design, fixes, and refinements during this session.

## Product Plan

The product is a local macOS CLI for exporting Apple Notes content already synced to the machine into Markdown files with metadata.

The implementation plan we followed:

1. Build a local Python CLI instead of a GUI or background sync service.
2. Use Apple Notes automation as the primary extraction path.
3. Use the local Notes store only for best-effort metadata enrichment when permissions allow.
4. Export one Markdown file per note with normalized YAML frontmatter.
5. Preserve folder hierarchy on disk.
6. Convert note HTML to Markdown.
7. Export note media and embedded assets in a filesystem-friendly way.
8. Handle locked notes explicitly with a tracking file and a second interactive pass.
9. Make the exporter resilient to Apple Notes automation failures by retrying in smaller batches.
10. Keep the implementation dependency-light and testable with standard-library tests.

## Key Decisions

- Chose a CLI over a desktop app for v1.
- Chose a hybrid design:
  - Notes automation for content
  - local store for extra metadata when available
- Treated local macOS-synced Notes data as the source of truth instead of attempting direct iCloud API access.
- Switched from a single giant JXA export to folder-by-folder AppleScript batching because the original approach timed out or stalled on a real library.
- Switched media extraction away from Notes attachment save commands toward inline HTML media extraction for embedded `data:` assets.
- Added a locked-note workflow that rechecks readability before prompting and overwrites the original locked-note stub on successful unlock.

## Major Prompt History

Below are the main prompts from the session, paraphrased into stable implementation prompts that match the work we actually carried out.

### 1. Initial product request

Prompt:
- Build a local Mac program that imports all notes from the user’s iCloud-backed Apple Notes account, including unencrypted contents and metadata, and exports them as Markdown files.

Impact:
- Established the whole product scope.
- Set the need for metadata, folder structure, and Markdown export.

### 2. Implementation request

Prompt:
- Implement the full planned local macOS Apple Notes exporter as a hybrid CLI.

Impact:
- Triggered the initial project scaffold, CLI, models, exporter, Notes automation reader, store reader, and tests.

### 3. Export command appears stuck

Prompt:
- Run it yourself and fix it until it works.

Impact:
- We reproduced the behavior on the real machine.
- Discovered that the original JXA “dump everything at once” approach was too slow.
- Reworked note retrieval into folder-by-folder AppleScript batches with visible progress logging.

### 4. Remove filename suffixes and add date prefixes

Prompt:
- Remove `-x-coredata-4` suffixes and prefix note filenames with dates in `YYYY-MM-DD` format.

Impact:
- Replaced ID-based suffix naming with date-first filenames.
- Kept short collision hashes only when necessary.

### 5. Investigate export failures like `Amie`

Prompt:
- Find out why certain notes had export errors, especially `Amie`, and fix media export.

Impact:
- Verified that the failing note contained inline base64 image data in its HTML body.
- Determined that Apple Notes attachment-save Apple events returned `-1703` for many of these cases.
- Added extraction of embedded `data:` media directly from note HTML.

### 6. Handle password-protected notes

Prompt:
- Export locked notes too by asking the user to use Touch ID or device password, and keep a tracking file for notes handled this way.

Impact:
- Added `_locked_notes.json`.
- Added `notes-export unlock-locked --output ...`.
- Added logic to show the note in Notes and re-fetch it after manual unlock.

### 7. Avoid prompting unnecessarily

Prompt:
- If unlocking one note unlocks others too, re-check each note first and only prompt when it is still locked.

Impact:
- Updated `unlock-locked` to fetch each tracked note before prompting.
- Notes already readable are exported automatically without user interaction.

### 8. Replace, do not duplicate, unlocked notes

Prompt:
- When a locked note is unlocked and exported, replace the original locked-note file instead of creating a duplicate.

Impact:
- Updated `unlock-locked` to reuse the tracked stub path and overwrite it in place.

### 9. Empty asset folders

Prompt:
- Explain why there are so many empty asset folders.

Impact:
- Identified eager asset directory creation as the cause.
- Updated media extraction so directories are created only when an embedded asset is actually written.

### 10. Move assets next to note files

Prompt:
- Place assets next to the original note, rename them to start with the note title, and update links accordingly.

Impact:
- Moved media output from `_assets/<note>/...` to sibling files like `2024-08-20-Anne-001.png`.
- Updated Markdown and frontmatter paths to match.

### 11. Large-folder export crash

Prompt:
- Fix the `-1741` Notes automation error during export.

Impact:
- Added automatic batch splitting and fallback logic in the note reader.
- Large body fetch failures no longer abort the whole export.

## Current Behavior Summary

As implemented now, the product:

- Exports notes into dated Markdown files
- Keeps media beside the note file
- Preserves folder hierarchy
- Tracks locked notes in `_locked_notes.json`
- Re-checks locked notes before prompting
- Replaces locked-note stub files when unlocked content is exported
- Handles large Apple Notes folders more defensively by splitting failing ranges

## Remaining Constraints

- Tags and some extra metadata still depend on Full Disk Access to the private Notes store.
- Some attachment types are still constrained by what Apple Notes scripting exposes.
- Locked notes still require user participation in the Notes app for the actual unlock step.
