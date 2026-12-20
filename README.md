# Slate

A fast, no-nonsense plain-text editor for Linux, built with Python, GTK 4, and GtkSourceView 5. Slate keeps the instant startup and clean interface of classic Notepad while adding headerbar tabs, session restore, crash recovery, inline formatting, and reliable encoding handling.

## Features

- **Headerbar tabs:** Drag-to-reorder, middle-click to close, `Ctrl+Tab` / `Ctrl+Shift+Tab` cycling, drag-and-drop to open, and single-instance CLI (`slate file`).
- **Session & crash recovery:** Restores open files, tab order, and cursor positions on launch; periodically snapshots unsaved tabs (including untitled ones) so work is never lost.
- **Formatting & typography:** **Format > Font...** picker, Bold (`Ctrl+B`), Italic (`Ctrl+I`), Underline (`Ctrl+U`), Strikethrough, word wrap, zoom (`Ctrl++`/`Ctrl+-`/`Ctrl+0` or `Ctrl` + scroll), and dark mode.
- **Find & Replace:** Live match count, highlight all matches, `F3` / `Shift+F3` navigation, match-case, and single-undo-step Replace All.
- **Utilities:** Go To Line (`Ctrl+G`), Time/Date (`F5`), Print (`Ctrl+P`), New Window (`Ctrl+Shift+N`), and a toggleable status bar.
- **Safe file handling:** Atomic saves, external change detection, and automatic encoding/BOM/line-ending preservation.

## Prerequisites (Debian / Ubuntu / Kali)

Slate uses system GTK 4 and GtkSourceView 5 bindings via PyGObject:

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-gtksource-5 python3-chardet
```

## Install

### Option 1: Install as a CLI command (`pipx`)

```bash
sudo apt install pipx
pipx install --system-site-packages .
make desktop   # adds Slate to your application menu
```

### Option 2: Install `.deb` package

```bash
sudo apt install ./dist/slate_1.0.0_all.deb
```

## Development & Running in an IDE

1. **Create a virtual environment** with access to system PyGObject packages:

   ```bash
   python3 -m venv --system-site-packages .venv
   source .venv/bin/activate
   pip install -e '.[dev,detect]'
   ```

2. **Point your IDE** (VS Code, PyCharm, etc.) to `.venv/bin/python` as the Python interpreter.

3. **Run from source:**

   ```bash
   make run
   # or: PYTHONPATH=src python3 -m slate [file ...]
   ```

4. **Run tests & checks:**

   ```bash
   make check   # ruff linter + unit tests + byte-compile
   make smoke   # GTK window smoke tests under Xvfb (requires: sudo apt install xvfb)
   ```

## Keyboard Shortcuts

| Action | Shortcut |
|---|---|
| New tab / Open / Save | `Ctrl+T` (`Ctrl+N`) / `Ctrl+O` / `Ctrl+S` |
| Save As / Save All | `Ctrl+Shift+S` / `Ctrl+Alt+S` |
| Close tab / Quit | `Ctrl+W` / `Ctrl+Q` |
| Next / Previous tab | `Ctrl+Tab` / `Ctrl+Shift+Tab` |
| Undo / Redo | `Ctrl+Z` / `Ctrl+Y` (`Ctrl+Shift+Z`) |
| Find & Replace | `Ctrl+F` / `Ctrl+H` (`Esc` to close) |
| Go To Line | `Ctrl+G` |
| Insert Time/Date | `F5` |
| Zoom In / Out / Reset | `Ctrl++` / `Ctrl+-` / `Ctrl+0` |

## Configuration & Storage

| Data | Location |
|---|---|
| Settings | `~/.config/slate/settings.json` |
| Session | `~/.config/slate/session.json` |
| Crash recovery | `~/.local/share/slate/recovery/` |

(`XDG_CONFIG_HOME` and `XDG_DATA_HOME` are respected.)

## License

MIT — see [LICENSE](LICENSE).
