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

## Working with multiple AI agents and git worktrees

Several AI agents may work on the repository in parallel. To keep their
changes isolated, every agent works in its own git worktree and branch:

- One task = one branch = one worktree. Never reuse another agent's
  worktree and never switch branches inside it.
- Create a worktree from an up-to-date `main`:
  ```powershell
  git fetch origin
  git worktree add -b <branch> ..\worktrees\<worktree-name> origin/main
  ```
- Run all commands (edits, tests, commits) inside that worktree.
- Commit with an explicit `Agent:` trailer, push the branch and open a
  Draft pull request.
- Do not merge your own PR; the owner reviews and merges it.
- Never force-push. If `main` has moved, merge or rebase `origin/main`
  into the branch without rewriting shared history.
- After the PR is merged, remove the worktree and delete the branch:
  ```powershell
  git worktree remove ..\worktrees\<worktree-name>
  git branch -d <branch>
  ```
- List active worktrees with `git worktree list`.

For workflow-verification tasks the owner may assign a Conventional Commits
prefix instead of a numeric task ID, for example
`chore/002-verify-github-workflow` in
`..\worktrees\lfr-002-verify-github-workflow`.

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
