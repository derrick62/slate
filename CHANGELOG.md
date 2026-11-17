# Changelog

## 0.3.0
- **Unsaved tabs survive a normal quit** (Notepad-style): quitting no longer nags; modified
  tabs, including untitled ones, are parked in the recovery store and come back in the same
  order on the next launch. Turn it off with *View > Remember Unsaved Tabs on Quit* or
  `keep_unsaved_on_quit: false` to get the old "save changes?" prompts. If a snapshot can't be
  written, the app falls back to prompting instead of losing work.
- **Detects files changed on disk** when the window gets focus or you switch tabs: unmodified tabs
  reload silently (cursor kept); tabs with unsaved edits ask *Keep My Version / Reload from Disk*;
  deleted files turn the tab "modified" so closing it asks first.
- **Headless GTK smoke tests** (`make smoke`, 30+ tests under Xvfb) and a CI job that runs them.
  CI fails, rather than skips, if GTK is missing.
- **Fixed:** quitting could leave the window open. GTK ignores `close()` called from inside the
  `close-request` handler, which the 0.2.0 "nothing to save" path did. Closing now runs from an
  idle callback.
- Recovery snapshot ids are validated (they become file names); session files record
  untitled tabs and exact snapshot ids (format version 2, version 1 files still load).

## 0.2.0
- Restructured into a proper package (`src/pynotepad`) with tests, CI and packaging.
- Tabs (`Gtk.Notebook`), drag-and-drop to open files, single-instance behaviour.
- Session restore: open files, active tab and cursor positions come back on launch.
- Settings in `~/.config/pynotepad/settings.json` (zoom, word wrap, theme, status bar,
  window size, autosave interval).
- Highlight all matches and live match counter in the find bar; match-case option.
- Autosave to a recovery store; unsaved work is restored after a crash.
- Encoding detection: BOMs, UTF-8, optional `chardet`, Windows-1252, ISO-8859-1.
  Original encoding, BOM and line endings are preserved on save.
- Atomic saves (write to a temp file, then rename) that keep file permissions.
- Notepad classics: F5 time/date, toggleable status bar, Go To Line, zoom.

## 0.1.0
- Single-file prototype.
