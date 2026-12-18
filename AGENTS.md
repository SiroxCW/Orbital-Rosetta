# AGENTS.md

Development guidelines for AI coding agents working on Orbital Rosetta.
Read this file fully before changing anything. Then read, in this order:

1. WORK.md: who builds what. Ask your human which person you work for.
2. contracts/README.md: the exact format of everything that is passed
   between the parts.
3. README.md and README-detailed.md: what the project is about.

## Context

- This project is built at the Grok Build Hackathon Vienna on Friday,
  18 December 2026.
- The build window is 12:00 to 18:00 CET. That is six hours in total. At
  18:00 `main` must be in a working, demo-ready state.
- The team has 4 people. Each of them may be running an AI agent, so you are
  one of up to 4 agents working on this repository at the same time.

What this means for you:

- You are not alone in this repository. `main` and other branches change
  while you work.
- Fetch often, and always pull before you branch and before you merge.
- Keep branches small and merge early. Long-lived branches cause conflicts
  with the other agents.
- Only touch files that belong to your task. Do not reformat, move or
  rename files that others may be editing.
- Never delete, overwrite or force-push a branch you did not create.
- If your task overlaps with something that already exists on `main` or on
  another branch, tell your human before you continue.

## 1. Git workflow (mandatory)

- **Never work on `main`.** Do not edit files or make commits while `main`
  is checked out. This applies to one-line fixes and documentation too.
- All work happens on a feature branch. There is no `dev` branch.
- The only thing that ever lands on `main` is the merge of another branch.
- Start every task like this:
  ```
  git switch main
  git pull
  git switch -c <type>/<short-name>
  ```
- Branch types: `feat`, `fix`, `docs`, `test`, `chore`.
  Example: `feat/orbit-context`, `fix/timestamp-shift`.
- One topic per branch. Keep branches small and short-lived.
- Commit small and often. Commit messages: imperative mood, one short line
  that says what changed, plus a body if the reason is not obvious.
- Push your branch with `git push -u origin <branch>`.

### Merging into `main`

You may merge your own feature branch into `main` and push it yourself. No
pull request and no human approval is needed. Merge when a human tells you
to, or when the feature is finished, the checks in section 2 pass and it is
considered safe.

1. On your branch, bring in the latest `main` and resolve conflicts there:
   ```
   git fetch origin
   git merge origin/main
   ```
2. Run the checks in section 2 on the branch.
3. Merge and push:
   ```
   git switch main
   git pull
   git merge --no-ff <branch>
   git push origin main
   ```
4. Delete the branch:
   ```
   git branch -d <branch>
   git push origin --delete <branch>
   ```
5. Do not stay on `main`. Start the next task on a new branch.

Rules for merging:

- If a human tells you to merge, do it. If the checks fail, say so first and
  merge only when the human confirms.
- Without a human instruction, never merge a branch that is broken or half
  finished.
- If the merge into `main` reports conflicts, run `git merge --abort`, fix
  them on your branch (step 1) and try again. Do not resolve conflicts on
  `main`.
- If the push is rejected because `main` has moved, run
  `git pull --no-rebase` and push again.
- Never force-push to `main` and never rewrite its history. On your own
  branch, use `--force-with-lease` if a force-push is unavoidable.
- If you notice you are on `main` with uncommitted changes, create a branch
  immediately (`git switch -c ...`); the changes come with you. If you have
  already made a normal commit on `main`, stop and tell the human. Do not
  push it.

## 2. Before you merge or say "done"

- Run what you changed. Report the exact commands you ran and their result.
- If you could not run or test something, say so plainly. Never claim that
  tests pass when you did not run them.
- `main` must stay runnable at all times. It is the demo.
- Check the diff for secrets, large data files and unrelated changes.

## 3. Secrets and data

- `config.json` holds API tokens and is listed in `.gitignore`. Never commit
  it. Never print, log or copy a token.
- Do not commit raw data, caches or generated output unless a human asks.
- External services: cache every response on disk and never fetch the same
  thing twice. Back off on HTTP 429. The SatNOGS Network API allowed about
  60 requests per hour in our test.
- SatNOGS data is licensed CC BY-SA 4.0. Keep the credit wherever the data
  or results derived from it are shown.

## 4. Folders

- Every person owns a set of folders. The list is in WORK.md, section 2.
  Change files only in the folders of the person you work for. If you need a
  change somewhere else, tell your human.
- Files in the repository root, `contracts/` and `.github/` belong to
  Adrian. The one exception: you may add a line to the dependency
  file. Do not reorder or reformat it.
- `data/` and `results/` are created while the app runs. They are never
  committed.
- Stay inside the repository folder.

## 5. Product rules

These protect the correctness of what the product tells people.

- **Unknown stays unknown.** Never guess a field name to fill a gap.
- **Every field needs evidence**, stored together with the field.
- **No circular evidence.** A signal used to calibrate something cannot
  also be shown as proof for it. Mark evidence as independent or not.
- **Never invent data, results or numbers.** Label illustrative values as
  illustrative.
- **A decoder is done only when tested.** Compile it, run it on all
  messages and compare the output with the decoded values. Compiling alone
  proves nothing.
- **Use orbit history.** For each message, use the orbit record closest in
  time. Never use one snapshot for a long period.
- **Check station timestamps** against the orbit before trusting them.
- **Keep claims within bounds.** Text in the UI and docs must stay within
  the section "What we claim and what we don't" in README-detailed.md.
- Deterministic work (parsing, orbit math, statistics) is plain code with
  tests. The language model is used only for judgment steps, and its
  decisions are logged so a person can follow them.

## 6. Code conventions

- Follow the language, framework and style already used in the repository.
  Do not introduce a new one without asking.
- Small functions and modules, clear names, type hints where the language
  supports them.
- No dead code and no commented-out blocks.
- Add a dependency only when it is needed, pin its version, and record it in
  the dependency file.
- Fail loudly with a clear message. No silent error handling.
- A bug fix comes with a test that would have caught the bug.
- No refactoring or reformatting that is unrelated to the task.
- Comments explain why, not what.
- Code, comments and docs are written in English.

## 7. Working with humans

- If something is unclear and a wrong guess would be costly or hard to
  undo, ask first. Otherwise take the simplest reading and state your
  assumption.
- Ask before any destructive command: deleting files or data,
  `git reset --hard`, `git clean`, force-pushing.
- Time is limited. Prefer the simplest thing that works. A working demo
  beats a complete feature list.
- End every task with a short report: what changed, what was tested, what
  is unverified, what should happen next.

## 8. Documentation

- When a feature or a claim changes, update README-detailed.md in the same
  branch.
- README.md stays short and high level.

## 9. Contracts between the parts (mandatory)

Four agents build four parts at the same time. The parts only fit together
if every handover has exactly the agreed format.

- `contracts/` defines every file and every API answer that one part hands
  to another. Read contracts/README.md before you write code that reads or
  writes one of them.
- **Never change anything in `contracts/`.** Only Adrian's agent may, and
  only when Adrian says so.
- **If a contract is unclear, or does not fit what you need: stop and tell
  your human.** Do not work around it. No renamed keys or columns, no extra
  files, no second format, no guessing what the other part "probably" sends.
- If your part writes a contract file: add a test that runs your code and
  checks the output with the check command and the schemas in `contracts/`.
  Your part is not done while that test fails.
- If your part reads a contract file: build and test against the file in
  `contracts/examples/`. Never write your own sample of another part's file,
  and never read another part's code to find out what it sends.
- Never import code from another person's folder. Parts meet only through
  the contract files and the API.
- Follow the general rules in contracts/README.md, section 2, exactly: UTC
  times in the two allowed forms, columns found by name, empty cell for "no
  value", files written in one step.
- Before you merge, run the check command on what your part produced and
  include the result in your report.
