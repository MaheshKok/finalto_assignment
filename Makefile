UV ?= $(shell command -v uv 2>/dev/null || echo "$(HOME)/.local/bin/uv")
UV_INSTALL_URL := https://astral.sh/uv/install.sh

.PHONY: help ensure-uv install run test coverage lint format clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-15s %s\n", $$1, $$2}'

ensure-uv: ## Install uv automatically if it is missing
	@if [ ! -x "$(UV)" ] && ! command -v uv >/dev/null 2>&1; then \
		echo "uv not found; installing uv..."; \
		if command -v curl >/dev/null 2>&1; then \
			curl -LsSf $(UV_INSTALL_URL) | sh; \
		elif command -v wget >/dev/null 2>&1; then \
			wget -qO- $(UV_INSTALL_URL) | sh; \
		else \
			echo "Error: install curl or wget so this Makefile can bootstrap uv."; \
			exit 1; \
		fi; \
	fi

install: ensure-uv ## Install dependencies via uv
	$(UV) sync --all-extras

run: install ## Install dependencies, then start the dashboard
	$(UV) run python -m src.main

test: install ## Install dependencies, then run the test suite
	$(UV) run python -m pytest tests/ -v

coverage: install ## Install dependencies, then write coverage reports under tests/coverage
	mkdir -p tests/coverage
	rm -rf tests/coverage/htmlcov tests/coverage/coverage.xml .coverage
	$(UV) run python -m pytest --cov=src --cov-report=term-missing --cov-report=html --cov-report=xml tests/ -v

lint: install ## Install dependencies, then check code with ruff
	$(UV) run ruff check src tests

format: install ## Install dependencies, then auto-fix formatting and imports
	$(UV) run ruff format src tests
	$(UV) run ruff check --fix src tests

clean: ## Remove virtual environment and caches
	rm -rf .venv __pycache__ .pytest_cache .ruff_cache .coverage tests/coverage/htmlcov tests/coverage/coverage.xml
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
