.PHONY: help install run test lint format clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-15s %s\n", $$1, $$2}'

install: ## Install dependencies via uv
	uv sync --all-extras

run: ## Start the dashboard (market data + trading simulator + web UI)
	uv run python -m src.main

test: ## Run the test suite
	uv run python -m pytest tests/ -v

lint: ## Check code with ruff (linting + import sorting)
	uv run ruff check src tests

format: ## Auto-fix formatting and import sorting
	uv run ruff format src tests
	uv run ruff check --fix src tests

clean: ## Remove virtual environment and caches
	rm -rf .venv __pycache__ .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
