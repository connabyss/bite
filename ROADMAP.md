# Roadmap

What Bite plans to do, and not do, through the end of 2027. It's a plan, not a promise of dates: the
[issues](https://github.com/connabyss/bite/issues) show what's moving now, and anyone can pick one up.

## What stays the same

Bite does one job: it checks whether the "fixed" in recent commits is true, by taking each change back out and
running the project's own tests. The free check needs no key, no account and no network beyond what the
project's tests use.

## Plans for the next year

- **More languages.** Ruby ([#86](https://github.com/connabyss/bite/issues/86)), PHP
  ([#184](https://github.com/connabyss/bite/issues/184)) and Deno
  ([#277](https://github.com/connabyss/bite/issues/277)), and monorepos with several test commands
  ([#187](https://github.com/connabyss/bite/issues/187)).
- **Check earlier.** A pre-commit hook ([#87](https://github.com/connabyss/bite/issues/87)), and `bite live` and
  `bite mcp` tested end to end in more coding AIs ([#186](https://github.com/connabyss/bite/issues/186),
  [#276](https://github.com/connabyss/bite/issues/276)).
- **Fewer wrong flags.** Every false alarm someone reports or a [Fool Bite](https://github.com/connabyss/bite/issues/156)
  entry finds becomes a test, so it can't come back.
- **Easier first run.** Every place a new user gets stuck ([#185](https://github.com/connabyss/bite/issues/185),
  [#246](https://github.com/connabyss/bite/issues/246)) gets fixed or explained.
- **Security.** Keep the fuzzer, CodeQL and Scorecard running, reach the OpenSSF Best Practices Silver badge,
  and close the gaps [GOVERNANCE.md](GOVERNANCE.md) names (a second maintainer).
- **More READMEs in more languages** ([#253](https://github.com/connabyss/bite/issues/253)).

## What Bite won't do

- **Fix your code for you.** Bite reports, and at most writes a missing test you choose to add. It never edits
  your project's code.
- **Use your Claude login or plan.** The paid step uses an Anthropic API key only (see AGENTS.md), and that
  won't change.
- **Phone home.** No telemetry, no accounts, no hosted service that sees your code. Besides what you ask for
  (cloning a link you give it, the paid step's API calls, git-lfs fetching your project's own files), the only
  network call Bite makes is the version check against PyPI.
- **Grade coding AIs against each other.** Bite checks claims in one project; it isn't a leaderboard.
- **Promise a commit has no other bugs.** It tests what a commit claimed, nothing more.
