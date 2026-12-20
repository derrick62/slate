# Changelog

All notable changes to **Slate** are documented in this file.

## [1.0.0] - 2026-12-20

Initial public release of **Slate**, a fast, no-nonsense plain-text editor for Linux (GTK 4 + GtkSourceView 5).

### Highlights
- **Headerbar tabs:** Tabs sit on the same line as the window close button, with drag-to-reorder, middle-click to close, `Ctrl+Tab` / `Ctrl+Shift+Tab` cycling, drag-and-drop to open, and single-instance CLI (`slate file`).
- **Session & crash recovery:** Open files, tab order, and cursor positions are restored on launch; unsaved tabs (including untitled ones) are snapshotted periodically and on quit so work is never lost.
- **Formatting & typography:** **Format > Font...** picker (family, weight, size saved in `settings.json`), Bold (`Ctrl+B`), Italic (`Ctrl+I`), Underline (`Ctrl+U`), Strikethrough, word wrap, zoom (`Ctrl +/-/0`), and dark mode.
- **Find / Replace & utilities:** Live match count, highlight all matches, `F3` / `Shift+F3` navigation, Replace All (single undo step), Go To Line (`Ctrl+G`), Time/Date (`F5`), Print (`Ctrl+P`), and New Window (`Ctrl+Shift+N`).
- **Safe file & encoding handling:** Atomic saves, external change detection, and automatic encoding/BOM/line-ending preservation.
- **Cross-distro packaging:** `.deb` package (`slate_1.0.0_all.deb`) with `.desktop` integration and `slate` PNG icon, plus Flatpak manifest (`packaging/org.slate.Slate.yml`).
