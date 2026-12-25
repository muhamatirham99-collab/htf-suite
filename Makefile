# HTF Trading Suite — developer task runner
# Usage: make <target>   (see `make help`)
SHELL := /bin/sh
PYTHON ?= python
PYTHONPATH := python
export PYTHONPATH
export MPLBACKEND := Agg

.PHONY: help install install-web test test-py test-web test-rust test-cpp test-go lint analyze grid serve web-dev build-web build-rust build-cpp docker-up docker-down clean

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## Install Python package with API and dev extras (editable)
	$(PYTHON) -m pip install -e "python[all,dev]"

install-web: ## Install dashboard dependencies
	cd web && npm install

test: test-py test-rust test-cpp test-go test-web ## Run every test suite (toolchains permitting)

test-py: ## Run Python tests (135 tests)
	$(PYTHON) -m pytest -q python/tests

test-rust: ## Run pure-Rust unit tests (no Python link)
	cargo test --manifest-path rust/Cargo.toml --no-default-features --lib

test-cpp: ## Configure, build and test the C++ grid engine
	cmake -S cpp -B cpp/build -DCMAKE_BUILD_TYPE=Release -DHTF_BUILD_TESTS=ON
	cmake --build cpp/build --parallel
	ctest --test-dir cpp/build --output-on-failure

test-go: ## Vet and test the Go gateway
	cd go && go vet ./... && go test ./...

test-web: ## Typecheck and run dashboard Jest tests
	cd web && npm run typecheck && npm test -- --watchAll=false

lint: ## Ruff check Python sources
	ruff check python/htf_suite python/tests

analyze: ## Run the deterministic 4000-bar demo into examples/output
	$(PYTHON) -m htf_suite analyze --demo --rows 4000 --seed 42 --out examples/output

grid: ## Reproduce the bundled 24-combination grid example
	$(PYTHON) -m htf_suite grid --rows 2000 --seed 42 --config examples/configs/conservative.yaml --grid-file examples/configs/grid_small.yaml --metric sharpe --out examples/grid

serve: ## Start the FastAPI service on port 8000
	$(PYTHON) -m htf_suite serve --host 0.0.0.0 --port 8000

web-dev: ## Start the Next.js development server
	cd web && npm run dev

build-web: ## Production build of the dashboard
	cd web && npm run build

build-rust: ## Build the Rust extension with maturin (needs maturin installed)
	maturin develop --release --manifest-path rust/Cargo.toml

build-cpp: ## Build the C++ grid engine
	cmake -S cpp -B cpp/build -DCMAKE_BUILD_TYPE=Release -DHTF_BUILD_TESTS=ON
	cmake --build cpp/build --parallel

docker-up: ## Build and start the Compose stack
	docker compose up --build -d

docker-down: ## Stop the Compose stack
	docker compose down

clean: ## Remove local build/test caches (keeps generated examples)
	find . -type d \( -name __pycache__ -o -name .pytest_cache -o -name .ruff_cache -o -name .next \) -prune -exec rm -rf {} +
	rm -rf python/build python/dist python/*.egg-info cpp/build web/out web/coverage
