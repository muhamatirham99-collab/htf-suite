## Summary

Briefly describe what this PR changes and why.

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Documentation / examples
- [ ] Refactor / maintenance
- [ ] Native component change (Rust / C++ / Go)
- [ ] Web dashboard change

## Verification

- [ ] `pytest -q python/tests` passes (135 tests on v1.0.0)
- [ ] `ruff check python/htf_suite python/tests` passes (if Python changed)
- [ ] Rust tests/build (if `rust/` changed): `cargo test --manifest-path rust/Cargo.toml --no-default-features --lib`
- [ ] C++ tests/build (if `cpp/` changed): CMake configure, build, `ctest`
- [ ] Go tests (if `go/` changed): `cd go && go test ./...`
- [ ] Web tests/typecheck/build (if `web/` changed): `npm test -- --watchAll=false`, `npm run build`
- [ ] SQL applied against PostgreSQL (if `sql/` changed)

If a toolchain was unavailable locally, note which checks were left to CI.

## Anti-repaint checklist (required for signal/feature/backtest changes)

- [ ] No new look-ahead (trailing windows only; HTF via `available_at` + `merge_asof` backward)
- [ ] Truncation or perturbation test added/updated
- [ ] Fill semantics kept consistent across Python and native mirrors (or documented divergence)

## Docs, changelog, examples

- [ ] Documentation updated (`docs/`, component README)
- [ ] `CHANGELOG.md` entry added under `[Unreleased]`
- [ ] Examples refreshed if headline results changed

## Screenshots (if UI changed)

Attach synthetic-data screenshots only. Do not include API keys, emails or account information.

## Related issues

Closes #
