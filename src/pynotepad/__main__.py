"""Entry point: ``python -m pynotepad [file ...]`` or the ``pynotepad`` command."""
from __future__ import annotations

import logging
import sys

_MISSING_GTK = """\
PyNotepad needs GTK 4 and GtkSourceView 5 with Python bindings.
On Kali / Debian / Ubuntu install them with:

    sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-gtksource-5

(Original error: {error})
"""


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(name)s: %(message)s")
    try:
        from .app import NotepadApp
    except (ImportError, ValueError) as error:
        print(_MISSING_GTK.format(error=error), file=sys.stderr)
        return 1
    return NotepadApp().run(sys.argv if argv is None else argv)


if __name__ == "__main__":
    sys.exit(main())
