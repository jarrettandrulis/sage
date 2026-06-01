# Makefile for Sage Server

.PHONY: run clean help requirements

# Python
PYTHON = python3
VENV = .venv
VENV_PYTHON = $(VENV)/bin/python3
VENV_PIP = $(VENV)/bin/pip3

help:
	@echo "Sage Server - Makefile"
	@echo ""
	@echo "Usage:"
	@echo "  make run          - Set up venv and start the Sage Server"
	@echo "  make venv         - Create virtual environment and install dependencies"
	@echo "  make clean        - Clean Python cache files and venv"
	@echo ""

$(VENV)/.last_install: requirements.txt
	@if [ ! -d $(VENV) ]; then \
		echo "Creating virtual environment..."; \
		$(PYTHON) -m venv $(VENV); \
	fi
	@echo "Syncing dependencies with requirements.txt..."
	@$(VENV_PIP) install --upgrade pip
	@$(VENV_PIP) install -r requirements.txt
	@touch $(VENV)/.last_install

venv: $(VENV)/.last_install

run: venv
	@echo "Starting Sage Server..."
	@$(VENV_PYTHON) -m sage_server.main

clean:
	@echo "Cleaning build artifacts and cache..."
	@rm -rf $(VENV)
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@echo "Clean complete"
