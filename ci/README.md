# CI, release and security workflows (activation pending)

The GitHub Actions definitions live here as regular files because the token
used to publish this repository did not include **Workflows: Read and write**
permission. GitHub rejects API writes under `.github/workflows/` without that
permission (`403 Resource not accessible by personal access token`), so they
are kept one directory away until activated.

| File | Purpose |
| --- | --- |
| `workflows/ci.yml` | Python 3.10–3.12 tests + coverage, Rust unit tests + maturin smoke test, C++ CMake/CTest + `htf_grid` smoke test, Go vet/test/build, web Jest/build/typecheck, PostgreSQL schema + migrations + seeds validation. |
| `workflows/release.yml` | Builds Python sdist/wheel with `python -m build`, runs `twine check`, smoke-tests the wheel and publishes a GitHub Release on `v*` tags. |
| `workflows/security.yml` | Dependency review on PRs, `pip-audit` on Python requirements and CodeQL for Python. |

## Activate

**Option A — GitHub web editor (fastest):** on GitHub, create the folder
`.github/workflows/` and add the three files from `ci/workflows/` preserving
their names. Commit directly to `main`. The CI workflow starts on that push,
and later on every push and pull request.

**Option B — grant permission and push with Git:**

```bash
mkdir -p .github/workflows
cp ci/workflows/*.yml .github/workflows/
git add .github/workflows && git commit -m "ci: activate GitHub Actions workflows"
git push
```

For a fine-grained personal access token, grant **Repository permissions →
Workflows: Read and write** (Contents write is already needed) or use a classic
PAT with the `workflow` scope. After pulling, you can delete this `ci/` copy;
it is only a staging location. Keep the files in `.github/workflows/` in the
repository so Actions runs on every push.

## Local equivalents

Every CI command can be run locally; see [`../Makefile`](../Makefile) and
[`../docs/DEVELOPMENT.md`](../docs/DEVELOPMENT.md):

```bash
pytest -q python/tests                                   # Python
cargo test --manifest-path rust/Cargo.toml --no-default-features --lib
cmake -S cpp -B cpp/build -DHTF_BUILD_TESTS=ON && cmake --build cpp/build -j && ctest --test-dir cpp/build
cd go && go vet ./... && go test ./...
cd web && npm install && npm test -- --watchAll=false && npm run build
```
