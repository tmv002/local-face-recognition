# AGENTS.md — rules for AI agents and contributors

This file defines mandatory rules for every AI agent and human contributor
working on this repository. The owner approves all decisions that change
these rules or the CI/CD configuration.

## Workflow rules (binding)

1. **Work only in a separate branch.** Never commit directly to `main`.
2. **One task = one branch.** Each unit of work gets its own branch;
   unrelated changes are not mixed.
3. **Use a separate git worktree per agent.** Agents operate in their own
   worktree/branch and never touch another agent's worktree.
4. **No direct push to `main`.** All changes reach `main` only through a
   reviewed pull request.
5. **No self-merge into `main`.** An agent must not merge its own pull
   request; merging is performed by the owner (or an owner-approved
   maintainer) after review.
6. **No force-push to shared branches.** `--force`, `--force-with-lease`
   and history rewriting are forbidden on shared/remote branches.
7. **Never delete other people's changes.** Do not overwrite, revert or
   drop commits, branches, tags or files authored by others without the
   owner's explicit decision.
8. **Never weaken tests to make CI pass.** Removing, skipping, `xfail`-ing
   (without a documented defect ID) or relaxing assertions to get a green
   build is forbidden.
9. **Always run the tests.** Before submitting a change, run the relevant
   test suite locally and include the result. CI must stay green.
10. **Always document changes.** Every change updates the relevant docs
    (`docs/`, `CHANGELOG.md`, ADRs) and explains "what/why/how".
11. **Never publish secrets.** No passwords, tokens, private keys,
    credentials, real `fr.conf`, real photos, biometric data or personal
    data may be committed or pushed, in code or in any file.
12. **No interaction with PROD without a separate, explicit task.**
    Do not connect to, publish to, or modify any production Home Assistant,
    MQTT broker, camera, lock or automation unless a dedicated task asks for
    it and the owner approved it.
13. **Preserve backward compatibility**, or document the agreed breaking
    change explicitly (ADR + changelog + owner sign-off). Silent breaking
    changes are forbidden.
14. **Do not change the agent rules or CI/CD on your own.** This file,
    `.github/workflows/`, branch protection and the review process may be
    changed only by an owner decision.

## Attribution (no identity impersonation)

- Every commit/PR identifies the **author** and the **AI agent** that
  produced it, without impersonating a GitHub user.
- Agents must not set `user.name`/`user.email` to the owner's identity to
  disguise their own work. Use the agent's own credentials if available, or
  an explicit marker such as a commit trailer:
  `Co-Authored-By: <agent-name> <agent-email>` (or `Agent: <name>`).
- Branch and PR names should be prefixed with the task ID and a short
  subject (e.g. `02.3/impl-config-flow`), never claiming another author.

## Definition of done

- Tests pass; coverage threshold is met (if configured).
- No secrets or generated artifacts committed.
- Documentation updated; CHANGELOG entry added for user-visible changes.
- Changes are self-contained and revertible.
