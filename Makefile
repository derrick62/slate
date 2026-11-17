PYTHON ?= python3

.PHONY: run test smoke lint format check desktop clean

run:
	PYTHONPATH=src $(PYTHON) -m pynotepad

# GTK-free core tests (the GTK smoke tests are skipped when GTK/display are missing)
test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -t .

# Window-level smoke tests under a virtual display (needs: sudo apt install xvfb)
smoke:
	xvfb-run -a env GTK_A11Y=none GSETTINGS_BACKEND=memory REQUIRE_GTK=1 PYTHONPATH=src \
	  $(PYTHON) -m unittest tests.test_gtk_smoke -v

lint:
	ruff check src tests

format:
	ruff check --fix src tests

check: lint test
	$(PYTHON) -m compileall -q src

desktop:
	install -Dm644 data/org.pynotepad.PyNotepad.desktop \
	  $(HOME)/.local/share/applications/org.pynotepad.PyNotepad.desktop
	-update-desktop-database $(HOME)/.local/share/applications

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -rf build dist *.egg-info src/*.egg-info .pytest_cache .ruff_cache
