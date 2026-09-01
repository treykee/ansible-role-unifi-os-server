# Molecule dev/test cycle helpers.
#
#   make setup       one-off: link the role onto the roles path, install deps
#   make converge    fast loop: one Debian 13 container, run the role
#   make verify      run the verify playbook against the live container
#   make login       shell into the running container
#   make test        full sequence on the 'default' scenario
#   make test-all    full sequence on the 'pipeline' scenario (all distros)
#   make destroy     tear the containers down
#   make lint        yamllint + ansible-lint
#   make check       offline validators (no containers, no network)

SCENARIO ?= default
HOST ?= uos-debian13

.PHONY: setup converge verify login test test-all destroy lint check all

all: lint check test

setup:
	bash .devcontainer/post-create.sh

converge:
	molecule converge -s $(SCENARIO)

verify:
	molecule verify -s $(SCENARIO)

login:
	molecule login -s $(SCENARIO) -h $(HOST)

test:
	molecule test -s $(SCENARIO)

test-all:
	molecule test -s pipeline

destroy:
	molecule destroy -s $(SCENARIO)

lint:
	yamllint .
	ansible-lint .

check:
	python3 tests/validate_role.py
	python3 tests/test_resolve_logic.py
