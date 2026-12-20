# Slate

A fast, no-nonsense plain-text editor for Linux, written in Python with
GTK 4 and GtkSourceView 5. It keeps what makes classic Notepad great (instant start,
clean UI, zero clutter) and adds the things you actually miss: headerbar tabs,
session restore, crash recovery, inline formatting, and sane encoding handling.

## Features

- **Headerbar tabs:** tabs sit on the same line as the window close button, with drag-to-reorder, middle-click to close, `Ctrl+Tab` / `Ctrl+Shift+Tab` cycling, drag-and-drop to open, and single instance (`slate file` opens a tab in the running window)
- **Find / Replace** bar with *highlight all matches*, live match count, `F3` / `Shift+F3` navigation, match-case, and Replace All (one undo step)
- **Formatting:** Bold (`Ctrl+B`), Italic (`Ctrl+I`), Underline (`Ctrl+U`), Strikethrough, **Format > Font...** picker, word wrap, zoom (`Ctrl +/-/0` or `Ctrl` + mouse wheel), dark mode, toggleable status bar
- **Go To Line** (`Ctrl+G`), **Time/Date** (`F5`), **Print** (`Ctrl+P`), **New Window** (`Ctrl+Shift+N`)
- **Status bar:** line/column, character count, zoom, line ending (LF/CRLF/CR), encoding
- **Session restore:** open files, the active tab and cursor positions come back on launch
- **Unsaved work is never lost:** quit without prompts and your unsaved tabs (even untitled ones) come back, in order,
  next launch. Edits are also snapshotted while you type, so a crash or power loss costs at most one autosave interval
- **External changes:** files modified by another program are reloaded (or you are asked, if you have unsaved edits);
  deleted files keep their text and are flagged so you can re-save them
- **Safe saving:** atomic writes (temp file + rename), permissions and symlinks preserved
- **Encoding aware:** BOMs, UTF-8, UTF-16/32, optional `chardet` detection, Windows-1252 fallback.
  The original encoding, BOM and line endings are written back on save

## Install (Kali / Debian / Ubuntu)

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-gtksource-5 python3-chardet
```

Run straight from the source tree:

```bash
make run                      # or: PYTHONPATH=src python3 -m slate [file ...]
```

Install as a command (PyGObject must come from apt, hence `--system-site-packages`):

```bash
sudo apt install pipx
pipx install --system-site-packages .
make desktop                  # adds PyNotepad to your application menu
```

Development environment:

```bash
python3 -m venv --system-site-packages .venv
. .venv/bin/activate
pip install -e '.[dev,detect]'
make check                    # ruff + core unit tests + byte-compile
make smoke                    # GTK window smoke tests under Xvfb (sudo apt install xvfb)
```

CI (`.github/workflows/ci.yml`) runs the lint and core tests on Python 3.10 and 3.12, plus the
smoke tests under Xvfb on Ubuntu 24.04. The smoke job sets `REQUIRE_GTK=1`, so a broken GTK setup
fails the build instead of quietly skipping the tests.

## Keyboard shortcuts

| Action | Keys |
|---|---|
| New tab / Open / Save | Ctrl+T (or Ctrl+N) / Ctrl+O / Ctrl+S |
| Save As / Save All | Ctrl+Shift+S / Ctrl+Alt+S |
| Close tab / Quit | Ctrl+W / Ctrl+Q |
| Next / previous tab | Ctrl+PageDown, Ctrl+Tab / Ctrl+PageUp, Ctrl+Shift+Tab |
| Undo / Redo | Ctrl+Z / Ctrl+Y (or Ctrl+Shift+Z) |
| Find & Replace | Ctrl+F or Ctrl+H (Esc closes the bar) |
| Go To Line | Ctrl+G |
| Insert time/date | F5 |
| Zoom in / out / reset | Ctrl++ / Ctrl+- / Ctrl+0, or Ctrl + mouse wheel |

## Where things are stored

| What | Location |
|---|---|
| Settings | `~/.config/slate/settings.json` |
| Session (open files) | `~/.config/slate/session.json` |
| Crash-recovery snapshots | `~/.local/share/slate/recovery/` |

`XDG_CONFIG_HOME` and `XDG_DATA_HOME` are honoured. Settings are plain JSON and are
validated on load (a hand-edit with a bad value falls back to the default for that key):

```json
{
  "font_size": 12,
  "word_wrap": false,
  "dark_mode": false,
  "show_status_bar": true,
  "keep_unsaved_on_quit": true,
  "autosave_interval": 30,
  "window_width": 900,
  "window_height": 650,
  "window_maximized": false
}
```

`autosave_interval` is the number of seconds between crash-recovery snapshots (`0` turns it off).

## How unsaved-work recovery works

Every modified tab is written to its own file in the recovery directory every
`autosave_interval` seconds (only if it changed). The file is deleted as soon as the tab is
saved, or closed with "Don't Save".

- **Crash / power loss:** snapshots left on disk at the next start are reopened as modified tabs.
- **Normal quit** (default, `keep_unsaved_on_quit: true`): there are no prompts. Every modified tab
  is snapshotted right then, and the session file records the tab order, so untitled tabs come back
  exactly where they were. If any snapshot cannot be written the app asks you instead, so nothing is
  silently lost. Set the option to `false` (or untick *View > Remember Unsaved Tabs on Quit*) if you
  prefer the classic "save changes?" prompt on quit.
- Closing a single tab with unsaved changes always asks.

## How external-change detection works

Each tab remembers the file's modification time and size from when it last read or wrote it.
When the window gains focus (or you switch to a tab) these are compared with the disk:

| On disk | Tab has no unsaved edits | Tab has unsaved edits |
|---|---|---|
| Changed | reloaded silently, cursor line kept | asks: Keep My Version / Reload from Disk |
| Deleted or moved | text kept, tab marked modified | same |

Only the visible tab ever asks a question; background tabs are checked when you switch to them.
Your own saves don't count as external changes.

## Project layout

```
src/slate/
  __main__.py   entry point, friendly error if GTK is missing
  app.py        Gtk.Application: single instance, shortcuts, startup restore
  window.py     main window: tabs, menus, status bar, save/close flows, autosave
  tab.py        EditorTab (buffer + view + file state) and TabLabel
  findbar.py    find / replace bar
  dialogs.py    error, "save changes?", "file changed on disk" and "go to line" dialogs
  --- no GTK below this line: importable and unit-tested without a display ---
  document.py   load/save with encoding + line-ending preservation
  encoding.py   BOM / UTF-8 / chardet / cp1252 detection, safe encoding
  fileio.py     atomic writes
  diskwatch.py  file signatures + changed/deleted detection
  storage.py    JSON read/write
  settings.py   Settings dataclass with validation
  session.py    Session dataclass
  recovery.py   RecoveryStore + Snapshot
  paths.py      XDG locations
tests/          unittest suites: GTK-free core, plus test_gtk_smoke.py (window level, needs Xvfb)
data/           .desktop file
```

Design rule: anything that does not need a widget lives in a GTK-free module so it can be
tested in CI without a display. The GTK layer stays thin.

## Known limitations / roadmap

- Whole file is read into memory; very large files (hundreds of MB) will be slow.
- External changes are checked on focus/tab switch, not live while the window stays focused.
- Smoke tests drive the window through its methods and actions, not by simulating real
  mouse/keyboard events or real file dialogs (those are stubbed).
- Mixed line endings are normalised to the file's dominant style on save.
- No printing, no tab detach/drag between windows.

## License

MIT, see `LICENSE`.
