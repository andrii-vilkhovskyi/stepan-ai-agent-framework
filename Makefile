# ─── Code Quality Commands ─────────────────────────────────────────────────────
# Python equivalents: phpcs → ruff lint, phpstan → mypy, php-cs-fixer → ruff format
#
# Quick start:
#   make install-dev   # Install dev tools
#   make check         # Run all checks (CI)
#   make fix           # Auto-fix everything possible
# ───────────────────────────────────────────────────────────────────────────────

.DEFAULT_GOAL := help
PYTHON := python3
PIP ?= pip3

# Colors
BLUE := \033[34m
GREEN := \033[32m
YELLOW := \033[33m
RED := \033[31m
RESET := \033[0m

## ── Setup ──────────────────────────────────────────────────────────

.PHONY: install-dev
install-dev: ## Install dev dependencies (ruff, mypy, pre-commit, pytest)
	@echo "$(BLUE)Installing dev dependencies...$(RESET)"
	$(PIP) install ruff mypy pre-commit types-PyYAML pytest pytest-cov --break-system-packages
	$(PIP) install -e . --break-system-packages 2>/dev/null || \
		$(PIP) install pyyaml --break-system-packages
	pre-commit install || true
	@echo "$(GREEN)✓ Dev tools installed. Pre-commit hooks active.$(RESET)"

## ── Linting (phpcs equivalent) ─────────────────────────────────────

# Sources scanned by lint/format/typecheck — keep in sync with pre-commit scope.
PY_SOURCES := orchestrator tests

.PHONY: lint
lint: ## Run Ruff linter (check only, no fixes)
	@echo "$(BLUE)Running Ruff linter...$(RESET)"
	ruff check $(PY_SOURCES)

.PHONY: lint-fix
lint-fix: ## Run Ruff linter with auto-fix
	@echo "$(BLUE)Running Ruff linter (auto-fix)...$(RESET)"
	ruff check $(PY_SOURCES) --fix
	@echo "$(GREEN)✓ Lint fixes applied.$(RESET)"

## ── Formatting (php-cs-fixer equivalent) ────────────────────────────

.PHONY: format
format: ## Run Ruff formatter
	@echo "$(BLUE)Running Ruff formatter...$(RESET)"
	ruff format $(PY_SOURCES)
	@echo "$(GREEN)✓ Code formatted.$(RESET)"

.PHONY: format-check
format-check: ## Check formatting without changes
	@echo "$(BLUE)Checking code format...$(RESET)"
	ruff format $(PY_SOURCES) --check

## ── Type Checking (phpstan equivalent) ──────────────────────────────

.PHONY: typecheck
typecheck: ## Run mypy strict type checking
	@echo "$(BLUE)Running mypy (strict mode)...$(RESET)"
	mypy --strict $(PY_SOURCES)

## ── File hygiene (matches pre-commit-hooks) ─────────────────────────

.PHONY: hygiene
hygiene: ## Run pre-commit file-hygiene hooks (whitespace, EOF, yaml/toml, etc.)
	@echo "$(BLUE)Running file-hygiene hooks...$(RESET)"
	@for hook in \
		trailing-whitespace \
		end-of-file-fixer \
		check-yaml \
		check-toml \
		check-added-large-files \
		check-merge-conflict \
		debug-statements; do \
		pre-commit run --all-files $$hook || exit $$?; \
	done

## ── Testing (phpunit equivalent) ────────────────────────────────────

.PHONY: test
test: ## Run pytest test suite
	@echo "$(BLUE)Running pytest...$(RESET)"
	pytest

.PHONY: coverage
coverage: ## Run pytest with coverage report (fails if below threshold)
	@echo "$(BLUE)Running pytest with coverage...$(RESET)"
	pytest --cov=orchestrator --cov-report=term-missing --cov-report=html --cov-fail-under=75
	@echo "$(GREEN)✓ Coverage report written to htmlcov/index.html$(RESET)"

## ── Combined Commands ───────────────────────────────────────────────

.PHONY: check
check: lint format-check typecheck hygiene test ## Run ALL checks (parity with pre-commit) — use in CI
	@echo "$(GREEN)✓ All checks passed.$(RESET)"

.PHONY: fix
fix: lint-fix format ## Auto-fix lint issues + format code
	@echo "$(GREEN)✓ All auto-fixes applied.$(RESET)"

## ── Pre-commit ──────────────────────────────────────────────────────

.PHONY: pre-commit
pre-commit: ## Run all pre-commit hooks on all files
	pre-commit run --all-files

## ── Utilities ───────────────────────────────────────────────────────

.PHONY: clean
clean: ## Remove caches and build artifacts
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	rm -rf build/ dist/ *.egg-info/
	@echo "$(GREEN)✓ Cleaned.$(RESET)"

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  $(BLUE)%-18s$(RESET) %s\n", $$1, $$2}'
