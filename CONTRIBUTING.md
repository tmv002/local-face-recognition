# Contributing

Thank you for your interest in contributing to Local Face Recognition.

## Before you start

1. Read [`AGENTS.md`](AGENTS.md) — its rules apply to everyone, including
   AI agents.
2. Check open issues and the roadmap (`ROADMAP.md`) to avoid duplicating
   work.
3. For any change that affects architecture or public behaviour, open an
   issue first to agree on the approach with the owner.

## Workflow

1. Create a branch from `main` named `<task-id>/<short-subject>`
   (e.g. `02.3/config-flow`).
2. Make focused, self-contained changes.
3. Add/update tests and run them locally.
4. Update documentation and `CHANGELOG.md`.
5. Open a pull request with a clear description (what, why, how, testing).
6. Do not merge your own PR; the owner or an owner-approved maintainer
   merges after review.

## Code style

- Python: follow PEP 8 and existing project conventions.
- Keep the integration compatible with the current supported Home Assistant
  Python version.
- No new dependencies without the owner's approval.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/)
(e.g. `feat:`, `fix:`, `chore:`, `docs:`, `test:`, `refactor:`).

## Secrets

Never commit secrets, credentials, real configuration, photos or biometric
data. If you find something sensitive, report it via `SECURITY.md` and do
not publish it.
