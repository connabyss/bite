"""Starter shelf: keeps a few fun, checked starter issues open on trawl, past-forever and bite.

Night Clerk's `shelf` job calls this once a day on CH's PC. A local model (LM Studio) suggests an idea; this file
decides whether it may be posted. The model never gets the last word: every number in the issue is recomputed by
a small, locked-down Python expression and, for Past Forever, by the engine itself. If they don't all agree, or the
idea names a file that isn't there, repeats an issue, or asks for something the repo already has (an example, a
built-in or library word, or a file that prints the same numbers), it is thrown away and logged.

Standard library only. Nothing here talks to GitHub: night_clerk.py does that through its write_allowed gate.
"""

import ast
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TRAWL, PF, BITE = "connabyss/trawl", "connabyss/past-forever", "connabyss/bite"
REPOS = (TRAWL, PF, BITE)
MARK = "<!-- starter-shelf -->"
KEEP_OPEN = 3       # unassigned starter issues to keep on each repo
MAX_PER_DAY = 2     # new issues per repo per day, at most
LABELS = {
    TRAWL: ["good first issue", "help wanted", "difficulty: easy", "trawl-language"],
    PF: ["good first issue", "help wanted", "difficulty: easy", "past-forever-language", "javascript"],
    BITE: ["good first issue", "help wanted", "difficulty: easy", "documentation"],
}
# Languages a README translation may be offered in (left-to-right only, so the page layout needs no work).
LANGUAGES = {"de": "German", "fr": "French", "it": "Italian", "id": "Indonesian", "tr": "Turkish",
             "hi": "Hindi", "ru": "Russian", "pl": "Polish", "uk": "Ukrainian", "nl": "Dutch"}

IDEA_SCHEMA = {"type": "object", "properties": {
    "topic": {"type": "string"},    # "perfect numbers below 10,000" / "German"
    "slug": {"type": "string"},     # "perfect" (the new example's file name) / "de" (language code)
    "hook": {"type": "string"},     # two or three fun sentences
    "bonus": {"type": "string"},    # one puzzle question for the comments
    "program": {"type": "string"},  # Past Forever: the whole example program. Trawl and Bite: ""
    "python": {"type": "string"},   # one Python expression that computes the answer. Bite: ""
    "expected": {"type": "string"},  # the exact output the example prints. Bite: ""
}, "required": ["topic", "slug", "hook", "bonus", "program", "python", "expected"]}

SYSTEM = {
    TRAWL: """You suggest one fun starter issue for Trawl, a stack language for hunting patterns in the integers.
A newcomer will write a short example program that prints a list of special numbers. Pick a classic number
curiosity that is NOT in the lists you are given: for example abundant numbers, Harshad numbers, twin primes,
factorions, Smith numbers, square triangular numbers, Fibonacci primes.
- topic: what it finds and the range, like "twin primes below 200".
- slug: the example's file name, lowercase letters only, like "twinprimes".
- hook: two or three short fun sentences about these numbers. Use only facts you are sure of.
- bonus: one puzzle question about them for the comments.
- program: "".
- python: ONE Python expression (no imports, no def, no lambda) that evaluates to the list of numbers, like
  [n for n in range(1, 200) if ...]. You may use range, sum, all, any, len, str, int, abs, min, max, sorted, pow.
- expected: the numbers separated by single spaces, exactly what python gives.
Plain short US English. Answer with JSON only.""",
    PF: """You suggest one fun starter issue for Past Forever, a tiny language whose numbers run forever to the left
(10-adic numbers). A newcomer will add a short example program. The language: `show 1 / 7` prints the 10-adic
value of 1/7, like `…857142857143  (this is 1/7)`. `x = 0` then `forever: x = 3 + 10 × x` then `show x` builds a
loop. Use × for multiply and − for minus. Pick something NOT in the example list you are given: for example a
family of fractions side by side, or sums of fractions.
- topic: what it shows, like "elevenths: 1/11 to 10/11 side by side".
- slug: the example's file name, lowercase letters only, like "elevenths".
- hook: two or three short fun sentences. Use only facts you are sure of.
- bonus: one puzzle question for the comments.
- program: the whole example, one statement per line, no comments.
- python: ONE Python expression (no imports) that evaluates to the list of the last 12 digits of each shown
  number, as integers, like [k * pow(11, -1, 10**12) % 10**12 for k in range(1, 11)].
- expected: "".
Plain short US English. Answer with JSON only.""",
    BITE: """You suggest one starter issue for Bite: translating its README into one more language. Pick ONE of
these language codes that is not already done: {codes}.
- topic: the language's English name.
- slug: the language code.
- hook: two short friendly sentences inviting speakers of that language. No facts about Bite beyond that its
  README is read by people and coding AIs.
- bonus: one short question for the comments, like a favorite word that has no English match.
- program: "". python: "". expected: "".
Plain short US English. Answer with JSON only.""",
}

ALLOWED_NAMES = {"range", "sum", "all", "any", "len", "str", "int", "abs", "min", "max", "sorted", "pow",
                 "divmod", "reversed", "list", "set", "map", "zip", "True", "False", "None"}
ALLOWED_NODES = (ast.Expression, ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.comprehension, ast.List,
                 ast.Tuple, ast.Set, ast.Name, ast.Load, ast.Store, ast.Constant, ast.BinOp, ast.UnaryOp,
                 ast.BoolOp, ast.Compare, ast.Call, ast.IfExp, ast.Subscript, ast.Slice, ast.keyword,
                 ast.operator, ast.unaryop, ast.boolop, ast.cmpop)


def safe_expression(src):
    """Raise ValueError unless src is one plain arithmetic expression: no imports, attributes, lambdas,
    assignments or names beyond a short list. Comprehension variables are fine."""
    if "#" in src:
        raise ValueError("no comments in the check (one would break the line it is pasted into)")
    tree = ast.parse(src.strip(), mode="eval")
    bound = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_NODES):
            raise ValueError(f"not allowed in the check: {type(node).__name__}")
        if isinstance(node, ast.Name) and node.id not in ALLOWED_NAMES | bound:
            raise ValueError(f"unknown name in the check: {node.id}")
        if isinstance(node, ast.Call) and not isinstance(node.func, ast.Name):
            raise ValueError("only plain function calls are allowed in the check")
        if isinstance(node, ast.Constant) and (isinstance(node.value, bool) or not isinstance(node.value, int)):
            raise ValueError("only whole numbers in the check (it is shown as code in the issue)")
        if isinstance(node, ast.Constant) and abs(node.value) > 10**15:
            raise ValueError("a number in the check is too big")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow) and not (
                isinstance(node.right, ast.Constant) and isinstance(node.right.value, int) and node.right.value <= 64):
            raise ValueError("a power in the check must be a small whole number (use pow(a, b, m) for big ones)")
    return src.strip()


def run_python(src, timeout=20):
    """The expression's value, worked out in a separate Python with no builtins but the safe ones."""
    src = safe_expression(src)
    names = sorted(ALLOWED_NAMES - {"True", "False", "None"})
    code = ("import builtins, json, sys\n"
            f"ok = {{k: getattr(builtins, k) for k in {names!r}}}\n"
            "v = eval(sys.stdin.read(), {'__builtins__': ok})\n"
            "print(json.dumps(list(v) if not isinstance(v, (int, str)) else v))\n")
    p = subprocess.run([sys.executable, "-I", "-c", code], input=src, capture_output=True, text=True,
                       timeout=timeout)
    if p.returncode:
        raise ValueError("the check didn't run: " + (p.stderr.strip().splitlines() or ["?"])[-1][:200])
    return json.loads(p.stdout)


def run_pf(clone, program, timeout=60):
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(program.strip() + "\n")
    try:
        p = subprocess.run(["node", "cli.js", f.name], cwd=clone, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8")
    finally:
        Path(f.name).unlink(missing_ok=True)
    if p.returncode:
        raise ValueError("Past Forever stopped: " + (p.stdout + p.stderr).strip()[:200])
    return p.stdout.strip()


def words(text):
    return " ".join(str(text).split())


def numbers_in(text):
    return set(re.findall(r"\d+", str(text).replace(",", "")))


def check_prose(idea, allowed):
    """The hook and bonus may only use numbers that the checked output or check contains (small ones are fine),
    and may not carry links, mentions, code or file paths: that's where a model makes things up."""
    for key in ("topic", "hook", "bonus"):
        text = idea.get(key, "")
        if not text.strip() or len(text) > 500:
            raise ValueError(f"{key} is empty or too long")
        if re.search(r"https?:|www\.|@|`|<|\[|\]|\\|[A-Za-z_]/[A-Za-z_]|\w\.(py|js|md|txt|trawl)\b", text):
            raise ValueError(f"{key} has a link, mention, code or file path")
        made_up = {n for n in numbers_in(text) if int(n) >= 13 and n not in allowed}
        if made_up:
            raise ValueError(f"{key} mentions numbers nobody checked: {', '.join(sorted(made_up))}")


# Where a repo already keeps examples, words and docs. An idea that any of these already covers is thrown away:
# a starter issue that asks for something the language already has wastes a newcomer's evening.
EXAMPLE_DIRS = ("examples", "playground/examples", "benchmarks")
DOC_FILES = ("docs/SPEC.md", "docs/STDLIB.md", "docs/GUIDE.md", "README.md")
WORD_DIRS = ("trawl/lib", "lib")
TEXT_SUFFIXES = {".md", ".trawl", ".txt", ".out", ".js", ".py", ".json"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", "bite_proof"}
# Words too common to tell two ideas apart ("perfect numbers below 10,000" keeps only "perfect").
PLAIN_WORDS = {"number", "numbers", "prime", "primes", "below", "under", "first", "digit", "digits", "sum", "sums",
               "side", "with", "from", "that", "their", "list", "example", "examples", "show", "shows", "fraction",
               "fractions", "value", "values", "loop", "loops", "every", "each", "until", "between", "integers"}


def example_stems(clone):
    """Every example's file name (without the extension) in every place the repo keeps examples."""
    clone = Path(clone)
    return sorted({f.stem.lower() for d in EXAMPLE_DIRS if (clone / d).is_dir()
                   for f in (clone / d).rglob("*") if inside(clone, f)})


def inside(clone, f):
    """A plain file in the checkout. A symlink could point anywhere on CH's PC, so it is never read."""
    return f.is_file() and not f.is_symlink() and not any(p.is_symlink() for p in f.parents if clone in p.parents)


def text_files(clone):
    for f in Path(clone).rglob("*"):
        if (f.suffix in TEXT_SUFFIXES and inside(Path(clone), f) and not SKIP_DIRS & set(f.relative_to(clone).parts)
                and f.stat().st_size < 1_000_000):
            yield f


def already_covered(repo, clone, idea, value):
    """Raise ValueError if the repo already has what the idea asks for: an example with that name or topic word
    in any examples folder, a built-in or library word with that name, or a file that already prints the same
    numbers."""
    clone, slug = Path(clone), idea["slug"]
    stems = example_stems(clone)
    keys = {slug} | {w.rstrip("s") for w in re.findall(r"[a-z]{5,}", idea["topic"].lower())
                     if w not in PLAIN_WORDS and w.rstrip("s") not in PLAIN_WORDS}
    for stem in stems:
        # Every telling word of the example's name must be in the idea: perfect_numbers covers "perfect numbers",
        # perfect_squares doesn't.
        parts = {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", stem) if w not in PLAIN_WORDS} - PLAIN_WORDS
        if re.sub(r"[^a-z0-9]", "", stem) == slug or (parts and parts <= keys):
            raise ValueError(f"an example named {stem!r} already exists")
    for d in WORD_DIRS:
        for f in (clone / d).rglob("*") if (clone / d).is_dir() else ():
            if inside(clone, f) and re.search(rf"^\s*:\s+{re.escape(slug)}\b", f.read_text("utf-8", "replace"), re.M):
                raise ValueError(f"the word {slug!r} already exists in {f.relative_to(clone).as_posix()}")
    for name in DOC_FILES:
        f = clone / name
        if inside(clone, f) and re.search(rf"`{re.escape(slug)}[` ]", f.read_text("utf-8", "replace")):
            raise ValueError(f"{name} already describes {slug!r}")
    if repo == TRAWL and len(value) >= 4:
        pattern = re.compile(r"(?<![\d+-])" + r",?\s+".join(map(str, value)) + r"(?!\d)")
        prints_it = pattern.search
    elif repo == PF and len(value) >= 2:
        tails = [str(v % 10**12).zfill(12) for v in value]
        prints_it = lambda text: all(t in text for t in tails)  # noqa: E731
    else:
        return
    for f in text_files(clone):
        if prints_it(f.read_text("utf-8", "replace")):
            raise ValueError(f"{f.relative_to(clone).as_posix()} already prints these numbers")


def verify(repo, idea, clone, existing_titles, pf_runner=run_pf):
    """(title, body, labels) for an idea that checks out, or ValueError saying why not. clone is a fresh copy of
    the repo on disk; existing_titles are the titles of every issue, open or closed."""
    idea = {k: str(idea.get(k, "")).strip() for k in IDEA_SCHEMA["properties"]}
    clone = Path(clone)
    lower = {t.lower() for t in existing_titles}
    if repo == BITE:
        code = idea["slug"]
        if code not in LANGUAGES:
            raise ValueError(f"{code!r} isn't on the list of languages")
        if (clone / "docs" / "i18n" / f"README.{code}.md").exists():
            raise ValueError(f"the README is already in {LANGUAGES[code]}")
        title = f"Add the README in {LANGUAGES[code]} (docs, beginner)"
        if any("readme" in t and LANGUAGES[code].lower() in t for t in lower):
            raise ValueError("an issue for that language already exists")
        check_prose(idea, set())
        return title, bite_body(code, idea), LABELS[BITE]

    slug = idea["slug"]
    if not re.fullmatch(r"[a-z][a-z0-9]{2,24}", slug):
        raise ValueError(f"bad file name {slug!r}")
    ext = ".trawl" if repo == TRAWL else ".txt"
    if (clone / "examples" / f"{slug}{ext}").exists():
        raise ValueError(f"examples/{slug}{ext} already exists")
    lang = "Trawl" if repo == TRAWL else "Past Forever"
    title = f"Add {idea['topic']} example ({lang}, beginner)"
    if title.lower() in lower or any(slug in t.replace(" ", "") for t in lower):
        raise ValueError("an issue like that already exists")
    value = run_python(idea["python"])
    if not isinstance(value, list) or not value or not all(isinstance(v, int) for v in value):
        raise ValueError("the check must give a non-empty list of whole numbers")
    already_covered(repo, clone, idea, value)
    if repo == TRAWL:
        if words(idea["expected"]) != " ".join(map(str, value)):
            raise ValueError("the expected output doesn't match the check")
        if len(value) > 40:
            raise ValueError("too many numbers for a starter example")
        expected = " ".join(map(str, value))
        check_prose(idea, numbers_in(expected) | numbers_in(idea["python"]))
        return title, trawl_body(slug, idea, expected), LABELS[TRAWL]
    out = pf_runner(clone, idea["program"])
    lines = out.splitlines()
    if len(lines) != len(value) or not 1 < len(lines) <= 12:
        raise ValueError(f"the program printed {len(lines)} lines but the check has {len(value)}")
    for line, v in zip(lines, value):
        m = re.match(r"…(\d{12})(\s|$)", line)
        if not m or m.group(1) != str(v % 10**12).zfill(12):
            raise ValueError(f"engine and check disagree: {line!r} vs …{str(v % 10**12).zfill(12)}")
    check_prose(idea, numbers_in(out) | numbers_in(idea["program"]) | numbers_in(idea["python"]))
    return title, pf_body(slug, idea, out), LABELS[PF]


# ---------------------------------------------------------------- the issue text

def glance(lang, files, check, time, contributing):
    return (f"> **At a glance:** {lang} · beginner · {time}\n> **Files:** {files}\n> **Check:** {check}\n"
            f"> **New here?** [CONTRIBUTING.md]({contributing}) has a \"Your first PR in 10 minutes\" walk-through.\n\n")


FOOT = ("\n\nOne starter issue per person at a time, so everyone gets a turn. Comment here to claim it.\n\n"
        f"{MARK}\n<sub>Opened by night-clerk-bite[bot] on CH's PC. The idea came from a local model; every number "
        "above was recomputed by code before posting.</sub>")


def trawl_body(slug, idea, expected):
    return (glance("Trawl (tests in Python)", f"new `examples/{slug}.trawl`, and add `\"{slug}\"` to `QUICK_EXAMPLES` "
                   "in `tests/test_trawl.py`", f"`trawl run examples/{slug}.trawl` prints the output below, then "
                   "`python -m pytest tests/test_trawl.py -k example --all`", "about 30 minutes",
                   "https://github.com/connabyss/trawl/blob/main/CONTRIBUTING.md")
            + f"{idea['hook']}\n\nWrite a short Trawl program that finds {idea['topic']}.\n\n"
            f"## Expected output\n\n```\n{expected}\n```\n\n## How\n\n"
            "- `use numbers` has helpers like `sigma`, `reverse ( x base -- y )` and `ndigits`, and `prime` is "
            "built in. The list is in [docs/STDLIB.md](https://github.com/connabyss/trawl/blob/main/docs/STDLIB.md).\n"
            "- See [examples/kaprekar.trawl](https://github.com/connabyss/trawl/blob/main/examples/kaprekar.trawl) "
            "for the house style: a short `#` comment at the top that explains the idea.\n"
            "- Adding the name to `QUICK_EXAMPLES` makes the tests check that the interpreter and the compiler agree.\n\n"
            f"## Done when\n\n- [ ] `trawl run examples/{slug}.trawl` prints the output above.\n"
            "- [ ] `python -m pytest tests/test_trawl.py -k example --all` passes (needs gcc or clang; CI runs it too).\n\n"
            f"Check the numbers yourself in Python:\n```python\nprint(*{idea['python']})\n```\n\n"
            f"Bonus puzzle for the comments: {idea['bonus']}" + FOOT)


def pf_body(slug, idea, out):
    return (glance("Past Forever (tests in JavaScript, Node 18+, no install)", f"new `examples/{slug}.txt`, and one "
                   f"check in `tests/run.js` using the `ex('{slug}.txt')` helper",
                   f"`node cli.js examples/{slug}.txt`, then `node tests/run.js` (0 failures)", "about 15 minutes",
                   "https://github.com/connabyss/past-forever/blob/main/CONTRIBUTING.md")
            + f"{idea['hook']}\n\n## What to do\n\n1. Add `examples/{slug}.txt` with this program and a one-line `#` "
            f"header that says what it shows:\n\n```\n{idea['program'].strip()}\n```\n\n"
            f"2. Add a check in [tests/run.js](https://github.com/connabyss/past-forever/blob/main/tests/run.js) with "
            f"`ex('{slug}.txt')` that pins the output (see how `towers.txt` is checked).\n\n"
            f"## Expected output\n\n```\n{out}\n```\n\n## Done when\n\n"
            f"- [ ] `node cli.js examples/{slug}.txt` prints the lines above.\n"
            "- [ ] `node tests/run.js` ends with 0 failures.\n\n"
            f"Check the digits in Python: `{idea['python']}`\n\nBonus puzzle for the comments: {idea['bonus']}" + FOOT)


def bite_body(code, idea):
    name = LANGUAGES[code]
    return (glance("Markdown, no code", f"new `docs/i18n/README.{code}.md`, plus the \"Read this in\" line near the top "
                   "of `README.md` and of each file in `docs/i18n/`", "`python -m pytest tests/test_i18n_readmes.py`",
                   "an hour or two", "https://github.com/connabyss/bite/blob/main/CONTRIBUTING.md")
            + f"{idea['hook']}\n\n## What to do\n\n"
            "1. Copy one of the translations in [docs/i18n/](https://github.com/connabyss/bite/tree/main/docs/i18n) "
            f"as your starting shape, and translate [README.md](https://github.com/connabyss/bite/blob/main/README.md) "
            f"into `docs/i18n/README.{code}.md`.\n"
            "2. Keep every command, code block, flag and link exactly as it is. Translate the words around them only.\n"
            f"3. Add a link to your file to the \"Read this in\" line near the top of `README.md` and of each "
            "translation.\n\n"
            f"Machine translation is fine as a first draft, but please read it through as a {name} speaker and fix "
            "anything that sounds off. Say in the PR how you checked it.\n\n## Done when\n\n"
            "- [ ] `python -m pytest tests/test_i18n_readmes.py` passes (it checks the links and that the code "
            "blocks match the English ones).\n\n"
            f"Bonus question for the comments: {idea['bonus']}" + FOOT)


# ---------------------------------------------------------------- what the model is shown

def prompt(repo, clone, open_titles):
    clone = Path(clone)
    if repo == BITE:
        done = {p.name.split(".")[1] for p in (clone / "docs" / "i18n").glob("README.*.md")}
        return SYSTEM[BITE].format(codes=", ".join(c for c in LANGUAGES if c not in done)), "Pick one."
    examples = example_stems(clone)
    return SYSTEM[repo], ("Examples that already exist: " + ", ".join(examples) + "\n\nIssues that already exist:\n"
                          + "\n".join(f"- {t}" for t in open_titles[:80]))


def unassigned_starters(issues):
    return [i for i in issues if "pull_request" not in i and not i.get("assignees")
            and any(lb["name"] == "good first issue" for lb in i.get("labels", []))]
