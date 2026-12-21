---
description: Split the uncommitted changes into logical commits per docs/knowledge/contributing.md, show the plan, commit after approval
allowed-tools: Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git add:*), Bash(git restore --staged:*), Bash(git commit:*), Read, Grep, Glob
---

Commit the uncommitted work in this repository the way `docs/knowledge/contributing.md` ("Commits") requires. Extra instructions from the
user: $ARGUMENTS

## 1. Look

Run `git status --short`, `git diff --stat` and `git diff` (and read untracked files that are not obviously generated).
Run `git log --oneline -15` to match the subjects and scopes already in use. Use what you know from this conversation
about why each change was made, and the issue numbers.

## 2. Plan

Group the changes into logical commits, the pieces a reviewer reads separately: API contract and plumbing, command
rules, web UI, demo data, translations, docs, site, tooling. Put a test with the change it proves, or in a directly
following `test(...)` commit. Order them so each commit builds on the earlier ones.

Show the plan as a numbered list. For each commit: the subject (`type(scope): imperative summary`, about 72
characters, the user-visible effect, issue in parentheses) and the exact paths. Add a body line when the why is not
obvious. Also list files you will NOT commit and why: secrets, `data/`, databases, `.claude/settings.local.json`,
generated output, scratch files. If one file mixes two concerns, say so and propose either one commit or `git add -p`
(only if the user agrees).

Then stop and ask: "Commit this plan?" Make no commit before the user answers.

## 3. Commit (after approval)

For each commit in order: `git add <paths>` (never `-A`, `.` or `commit -a`), check `git diff --staged --stat`, then
`git commit` with the subject and body. The repo's hooks reject a bad subject or a staged secret; fix the cause, do not
bypass them (`--no-verify` is not allowed). End by showing `git log --oneline` for the new commits and `git status`.

## Never

- push, amend, rebase, reset or rewrite existing commits;
- make `wip`, `more` or "fix review" commits;
- run the gates (ruff, mypy, pytest); say they are still to run before pushing.
