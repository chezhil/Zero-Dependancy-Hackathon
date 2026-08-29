PYTHON ?= python3.14

.PHONY: all run test clean

# One command to a runnable artifact — no venv needed, stdlib only.
all: run

run:
	$(PYTHON) -m src.cli index .

test:
	$(PYTHON) -m unittest discover -s tests -v

clean:
	rm -rf index.db `find . -name __pycache__`
