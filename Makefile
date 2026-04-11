.PHONY: help install run test lint clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-15s %s\n", $$1, $$2}'

install: ## Install dependencies into a virtual environment
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

run: ## Start the dashboard (market data + trading simulator + web UI)
	.venv/bin/python -m src.main

test: ## Run the test suite
	.venv/bin/python -m pytest tests/ -v

lint: ## Run basic linting checks
	.venv/bin/python -m py_compile src/main.py
	@echo "Syntax OK"

clean: ## Remove virtual environment and caches
	rm -rf .venv __pycache__ src/__pycache__ tests/__pycache__
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
