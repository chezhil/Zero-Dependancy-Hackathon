PYTHON ?= python3.14

.PHONY: all run test deps demo repro clean

# One command to a runnable artifact — no venv needed, stdlib only.
all: run

run:
	$(PYTHON) -m src.cli index .

test: deps
	$(PYTHON) -m unittest discover -s tests -v

# Fails the build if anything outside the standard library is imported.
deps:
	$(PYTHON) tools/check_deps.py

# A guided tour: builds a sample corpus and runs ten searches against it.
demo:
	$(PYTHON) tools/demo.py

# Reproducible Build challenge: two builds, one hash.
repro:
	$(PYTHON) tools/repro.py

clean:
	rm -rf index.db .repro .demo `find . -name __pycache__`
