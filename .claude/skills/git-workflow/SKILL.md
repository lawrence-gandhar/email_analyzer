---
name: git-workflow
description: Use when about to commit, write a commit message, create or switch a branch, merge, pull, rebase or push in this repository, or when git reports diverged branches or a refused fast-forward.
---

# Git workflow

The history is **one straight line**. Each branch is either at the same commit as the one before it or
ahead of it. Two branches never each hold commits the other lacks.

```
main ──→ chore/scaffold ──→ feature/shared-kits   (each contains the one before)
```

## The flow, in this order

Every change goes through these steps. Never commit on `main`.

1. **Pull.** `git fetch --all --prune`, `git switch main`, `git pull --ff-only`. Stop if `main` is diverged.
2. **Create the branch** from that `main`: `git switch -c feature/<topic>` (or `fix/<topic>`).
3. **Merge with main.** Before committing, and again before the PR if `main` moved, bring the branch level
   with it: `git fetch origin && git merge --ff-only origin/main` (on a branch with no commits yet this
   is a no-op). If it refuses, the branch has diverged: stop and ask (see "Merge and pull").
4. **Commit the changes**, as in "Commit" below (tests, README, staged by path, message).
5. **Raise the PR.** `git push -u origin <branch>`, then `gh pr create --base main` with a short summary
   and test plan, ending with the attribution line the session gives.
6. **Merge the PR.** `gh pr merge <number> --merge` (the repo's existing PRs are merge commits), then
   `git switch main` and `git pull --ff-only` so local `main` has it. Leave the branch unless asked to
   delete it.

Steps 1-4 are taken when the owner asks for a change to be built or committed. Steps 5 and 6 are taken only
when the owner asks to raise the PR or merge it ("raise PR and merge" covers both). Report what was done
after each step; if tests fail or a step is refused, stop there.

## When to act

| Action | Allowed when |
|---|---|
| Commit | The owner asks, or an approved plan has a commit step |
| Create a branch | The owner asks for one, or starts a change that needs a commit (step 2 of the flow) |
| Merge, push, open a pull request, merge a PR | The owner asks for that action; asking to commit is not asking to merge or push |
| Rebase, amend or reset published commits, force push, delete a branch | The owner asks, after hearing what will be lost or rewritten |

## Branches

Work on the branch that is checked out. A new stage or follow-up fix goes on it too.

When the owner asks for a new branch, cut it from the newest commit, named `feature/<topic>` or
`fix/<topic>`:

```bash
git fetch --all --prune
git for-each-ref --sort=-committerdate --format='%(refname:short)' refs/heads refs/remotes
git merge-base --is-ancestor <other-branch> HEAD   # exit 0 for every branch: HEAD is the newest
git switch -c feature/<topic>
```

If some branch fails that check, say which, and ask where to start. After branching, commit only on
the new branch.

If `main` is checked out and the change needs a commit, ask which branch it belongs on.

## Commit

1. `git status --short` and `git branch --show-current`. Read what changed.
2. Run the tests for what changed ([README](../../../README.md), "Test"). Report a failure instead of
   committing it.
3. Update `README.md` in the same commit when behaviour, setup, settings, commands, upgrade steps or
   tests change.
4. Stage the files of this one change by path. Leave unrelated changes unstaged.
5. `git diff --cached --stat`. No `.env`, keys, passwords, uploaded files, backups or personal data.
6. Commit, then `git status --short` to confirm.

One commit holds one change that works on its own.

## Commit messages

```
<type>: <what this change does>

<why, when the subject does not already say it>

<attribution lines the session gives, if any>
```

| Type | For |
|---|---|
| `feat` | Something a user can now do |
| `fix` | A wrong behaviour corrected |
| `refactor` | Code moved or reshaped, same behaviour |
| `test` | Tests only |
| `docs` | Documents only |
| `chore` | Tooling, build, dependencies |

The subject is lower case, starts with a verb, has no full stop, and says what changed.

| Instead of | Write |
|---|---|
| `updated` | `fix: show failed emails on the results page` |
| `changes` | `feat: add subject filters to a mailbox` |
| `wip` | Finish the change, then commit it |

## Merge and pull

Fast-forward only, so no merge commits and no second line of history:

```bash
git fetch --all --prune
git rev-list --left-right --count <target>...<source>   # "0 N": safe. Both above 0: diverged.
git switch <target>
git merge --ff-only <source>
```

Run the tests on the result. To update the current branch use `git pull --ff-only`.

**Diverged, or `--ff-only` refused:** stop. Show the commits on each side
(`git log --oneline --left-right <target>...<source>`) and ask the owner how to join them. Rebasing
unpublished commits is the usual answer; run it once they agree.

## Push

```bash
git fetch --all --prune
git rev-list --left-right --count @{upstream}...HEAD    # left must be 0
git push                                                # first time: git push -u origin <branch>
```

A rejected push means the remote moved: treat it as diverged.

## Finishing a stage

Report the branch, what was committed, and how far it is ahead of its remote and of `main`. Offer the
fast-forward merge or the push; do neither until asked.
