PYTHON ?= python3.14

.PHONY: all run test deps clean

# One command to a runnable artifact — no venv needed, stdlib only.
all: run

run:
	$(PYTHON) -m src.cli index .

test: deps
	$(PYTHON) -m unittest discover -s tests -v

# Fails the build if anything outside the standard library is imported.
deps:
	$(PYTHON) tools/check_deps.py

clean:
	rm -rf index.db `find . -name __pycache__`
