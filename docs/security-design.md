# Bite's security design

What you can and can't expect from Bite in terms of security, and why we think those promises hold (an
"assurance case"). To report a hole, see [SECURITY.md](../SECURITY.md). How the code fits together:
[architecture.md](architecture.md).

## What you can expect

1. **Bite's own steps never change your project's code.** Every check runs on a fresh copy made with
   `git archive`. Your code, branches and git history are only read, and the paid step's worker only edits its
   copy. Two exceptions, said plainly:
   - **`bite_proof/`** is Bite's own output folder in your project. Bite reuses it, overwrites its report files
     there (`report.html`, `FREE_REPORT.md`, `COMMENT.md`, `results.json` and others), and replaces
     `bite_proof/missing_tests/` on each run that gets as far as saving results. It writes a `.gitignore` there
     when there isn't one; that keeps new files out of git, but a file git already tracks stays tracked. Keep your
     own files somewhere else.
   - **`node_modules/`** in a JavaScript project is linked into each copy, not copied, so Node finds your
     packages. A test that writes into `node_modules` (a cache, say) writes into your real one.
2. **Your API key stays yours.** Bite reads it from `ANTHROPIC_API_KEY` or `key.txt` and sends it only to
   Anthropic, through the Agent SDK, for the paid step. It is removed from the environment of every test run
   (`bite.run_cmd` drops every `ANTHROPIC_*` and `CLAUDE_*` variable), and the worker may not read `key.txt` or
   `.env` files.
3. **The paid step's worker stays inside its copy.** It may read and write only files inside the copy, never
   `.git` or a secret file, and may run only commands the filter allows (read-only tools, the project's test
   command, the programs you list). Files that can run code or steer an agent (`.github/*`, `CLAUDE.md`,
   `Makefile`, `*.sh` and others) are held back for a person to review instead of being written.
4. **Nothing is sent anywhere you didn't ask for.** No telemetry. The network calls are: the PyPI version check,
   a `git clone` of a link you give it, git-lfs fetching your own project's files, and the paid step's API calls.
5. **The GitHub Action doesn't hand secrets to pull request code.** It runs on `pull_request`, where a pull
   request from a fork gets a read-only token and no secrets, and its comment breaks every @mention so a commit
   title can't ping strangers.

## What you can't expect

- **Bite runs your project's tests, so it runs your project's code**, with your user's rights. That is the
  point of a test run, and Bite can't make untrusted code safe. Checking a project you don't trust? Set
  `contain_command` (AGENTS.md) so every test and worker command runs in a Docker box with no network (see the
  next two points).
- **The command filter is a guard rail, not a sandbox.** It is tested and fuzzed hard, but a box
  (`contain_command`) is the real wall. Use one for untrusted projects.
- **Bite doesn't check your box.** `contain_command` is a template you write: Bite fills in the project folder and
  the command and runs it. It doesn't check that it really starts Docker, turns the network off (`--network none`)
  or mounts only the copy. Write it with those, and try it once by hand before you trust it.
- **A result is not a security review** of your code. Bite tests what a commit claimed, nothing more.

## Threat model

| Who | What they control | What they might try |
|---|---|---|
| The project being checked | its code, tests, test output, commit messages, `.bite.ini` | make Bite run more than its tests, read the key, write outside the copy, ping people from a comment |
| The paid step's worker (an AI) | the commands and file edits it asks for | run a dangerous command, read secrets, edit files that run later (CI, hooks, agent settings) |
| A pull request author (Action) | the code and commits in their pull request | get the workflow's secrets or a write token |
| Someone on the network | traffic between Bite and PyPI, GitHub, Anthropic | tamper with downloads or read the key |

## Trust boundaries

1. **Bite and the project's code.** Crossed every time a test runs. Guarded by the copy, the scrubbed
   environment, and optionally the Docker box.
2. **Bite and the worker.** Crossed on every tool call. Guarded by `bite.make_permission`: `read_ok`,
   `edit_ok`, `command_ok` and the review-only list.
3. **Test output and the next command.** Failed test names from the output can be put on a rerun command line.
   Guarded by an allowlist of characters (`recent.SAFE_ID`): anything else and the whole suite reruns.
4. **Commit text and GitHub.** Commit titles are quoted in comments. Guarded by `recent.no_pings`.
5. **This repo and PyPI.** Releases go out only from `publish.yml` through Trusted Publishing, signed by Sigstore.

## Secure design principles applied

- **Least privilege:** every workflow starts with `permissions: {}` or read-only and adds only what one job
  needs; the worker gets only the tools and folders its job needs.
- **Fail-safe defaults:** the command filter is an allowlist; anything it can't read (odd quoting, unknown
  programs, a path it can't resolve) is refused. A rerun name it can't vouch for means the whole suite runs.
- **Complete mediation:** every worker tool call goes through one permission function; there is no other path.
- **Economy of mechanism:** no runtime dependencies, standard library only, so there is less code to trust.
- **Separation:** the worker writes a test, but Bite runs it, twice, and a second fresh worker judges it.
- **Open design:** all of it is public, including the tricks that still fool it ([TRICKS.md](../TRICKS.md)).

## Common weaknesses and how they're countered

| Weakness | Where it could happen | What counters it |
|---|---|---|
| OS command injection (CWE-78) | the worker's commands; rerun commands built from test output | the command filter (`command_ok`, `DANGER`, `SAFE_COMMANDS`, `SAFE_GIT`), the rerun name allowlist; both fuzzed by Atheris |
| Path traversal and link following (CWE-22, CWE-59) | the worker's file reads and writes | `inside()` resolves the real path, symlinks included, and refuses anything outside the copy; fuzzed against `os.path.realpath` |
| Exposure of secrets (CWE-200, CWE-522) | test runs, worker reads, logs | key removed from test environments, secret files refused, fuzz CI logs print no inputs |
| Untrusted code in CI with secrets (CWE-829) | the GitHub Action and this repo's workflows | pull request code runs only under `pull_request` (the one `pull_request_target` workflow, `welcome.yml`, never checks out pull request code), actions pinned to commit SHAs, hash-pinned Python tools |
| Unwanted notifications (spam via mentions) | pull request comments | `no_pings`, tested with Hypothesis property tests |
| Crashes on odd input (CWE-20) | test output, odd repos, odd file names | allowlists where data becomes code, hundreds of odd-input tests, the fuzzer checks the filters never raise |
| Tampered downloads (CWE-494) | Bite's own release | Trusted Publishing, Sigstore-signed PyPI releases ([SECURITY.md](../SECURITY.md#check-a-release)) |

## How this is checked

- About 670 offline tests on Linux, macOS and Windows, at least 80% statement coverage, enforced in CI.
- [Atheris](https://github.com/google/atheris) fuzzing of the command filter, the worker's file access and the
  rerun command (`tests/fuzz_atheris.py`), and of every reader of text Bite didn't write: MCP messages, the
  Claude Code hook's transcript, test output, commit titles, source files, diffs and `.bite.ini`
  (`tests/fuzz_parsers.py`, which checks they never crash). 1 minute each on pull requests that touch them,
  10 minutes each every week (`.github/workflows/fuzz.yml`). Inputs it once crashed on stay fixed in
  `tests/test_fuzz_finds.py`.
- CodeQL and OpenSSF Scorecard on every merge to `main`; Dependabot for dependencies; ruff in CI.
