PYTHON ?= python3

.PHONY: lint test check init

lint:
	bash -n scripts/init_project.sh
	bash -n scripts/check.sh
	$(PYTHON) -m py_compile bin/research-init bin/research-update
	$(PYTHON) -m compileall -q tests

test:
	$(PYTHON) -m unittest discover -s tests

check:
	bash scripts/check.sh

init:
	./scripts/init_project.sh
