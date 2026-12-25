# Contributing to HTF Trading Suite

Thanks for considering a contribution! Bug reports, docs fixes, tests,
native-parity improvements and thoughtful features are all welcome.

## Ways to contribute

- **Report a bug** using the bug report issue template. Include reproduction
  commands, expected vs actual behaviour, OS/Python version and whether native
  modules were loaded (`htf version`).
- **Propose a feature** with a clear problem statement and how it fits the
  anti-repaint invariant. Open an issue before large PRs.
- **Improve docs or examples** — small focused PRs are ideal.
- **Port/verify native code** — run the Rust, C++, Go or web suites on platforms
  our workflows do not cover yet and report results.

## Ground rules

1. **Causality first.** No feature may read future bars. Any change to
   `htf.py`, `confluence.py`, `signals.py`, `pipeline.py`, `backtest.py` or
   their native mirrors needs a truncation test or a documented reason why it
   cannot affect signals.
2. **Python is the reference.** If you change fill or indicator semantics,
   update the Python engine and tests first, then mirror Rust/C++ and note the
   change in `docs/ARCHITECTURE.md`.
3. **No secrets or personal data.** Never commit API keys, `.env` files, real
   account exports or private exchange data.
4. **Be kind.** Follow `CODE_OF_CONDUCT.md`.

## Development setup

```bash
git clone https://github.com/muhamatirham99-collab/htf-suite.git
cd htf-suite
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1 | Unix: source .venv/bin/activate
pip install -e "python[all,dev]"
pip install pre-commit && pre-commit install
```

Full per-language commands live in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

## Pull request checklist

- [ ] Branch from `main`; keep the PR focused.
- [ ] `pytest -q python/tests` passes.
- [ ] `ruff check python/htf_suite python/tests` passes.
- [ ] Affected native/web targets were built and tested, or the PR states
      which toolchains were unavailable locally.
- [ ] New behaviour has tests and documentation.
- [ ] `CHANGELOG.md` has an entry under `[Unreleased]` for user-visible changes.
- [ ] No generated caches, lock files, large binaries or secrets are committed.
- [ ] Screenshots use synthetic data only.

## Commit messages

Use short imperative subjects with a conventional prefix when possible:
`feat: ...`, `fix: ...`, `docs: ...`, `test: ...`, `refactor: ...`,
`chore: ...`. Reference issues with `Closes #123` in the body.

## Review process

Maintainers try to review within a few days. Reviews focus on correctness,
causality, test coverage, cross-language consistency and documentation. We may
ask to split large PRs; please don't take it personally.

## License of contributions

Unless you explicitly state otherwise, contributions to the core, web, SQL and
docs are licensed under MIT, and contributions to `rust/`, `cpp/` and `go/`
are licensed under Apache-2.0 (matching the files you modify). By submitting a
PR you confirm you have the right to license the work under those terms.
