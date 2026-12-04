# File Diff Wizard

A local, dependency-free project audit tool: diff comparison + static bug
detection + summarization + suggestions, in one consolidated report.

No API keys, no `pip install` — pure Python 3 standard library.

## Usage

```bash
cd file_diff_wizard   # wherever you cloned it

# Audit up to 4 individual files
./file_diff_wizard.py app.py utils.py

# Scan an entire project directory
./file_diff_wizard.py ./myproject

# Compare two versions of a file
./file_diff_wizard.py old_version.py new_version.py --diff

# Compare two directory trees
./file_diff_wizard.py ./v1 ./v2 --diff

# Diff a git repo's working tree (including new, untracked files) against HEAD
./file_diff_wizard.py ./myproject --git

# Show the line-by-line diff too, and report issues anywhere in changed files
./file_diff_wizard.py ./myproject --git --show-diff --all-lines

# ...or staged changes only
./file_diff_wizard.py ./myproject --git --staged

# JSON or HTML output
./file_diff_wizard.py ./myproject --format json --output report.json
./file_diff_wizard.py ./myproject --format html --output report.html

# Only show Warning+ severity, High confidence findings
./file_diff_wizard.py ./myproject --min-severity warning --min-confidence high

# Full detail with code snippets
./file_diff_wizard.py ./myproject --details
```

Run `./file_diff_wizard.py --help` for the full option list.

### How diff modes work

With `--diff` or `--git`, only the files that changed are analyzed, and only
issues on lines that were added or changed are reported, like a pull request
review. The report lists each changed file with its status and line counts,
and says how many more issues sit on unchanged lines of those files. Add
`--all-lines` to include them. `--git` on a subfolder only looks at changes
under that folder, and includes new untracked files unless you pass
`--no-untracked`. JSON output includes every file's unified diff and changed
line numbers; HTML output shows each file's diff in a collapsible block.

Note: an issue caused by a change on another line (for example, deleting the
last use of an import) is not reported in changed-lines mode, because the
import line itself didn't change. Use `--all-lines` to catch those.

Exit codes, handy for CI gating:

| Code | Meaning |
|------|---------|
| `0`  | No Critical-severity issue found |
| `1`  | Usage error (bad flag, missing path, nothing to scan) |
| `2`  | At least one Critical-severity issue found |

## What it checks

- **Security**: hardcoded secrets/API keys, AWS access keys, embedded private
  keys, `eval`/`exec` (Python) and `eval`/`new Function` (JS/TS), SQL string
  concatenation, unsanitized `innerHTML`.
- **Logic**: bare `except:`, overly broad `except Exception:`, mutable default
  arguments (Python), loose `==`/`!=` (JS/TS).
- **Anti-patterns**: wildcard imports, very long functions.
- **Maintenance**: unused imports (Python, via `ast`), TODO/FIXME/HACK markers.
- **Style**: leftover `print`/`console.log` debug statements.

Python files get extra precision via the `ast` module (real syntax tree, not
just regex). Code-only rules such as `eval`, `console.log`, `print` and loose
equality ignore matches inside comments and string literals. Other languages (`.js/.ts/.java/.go/.rb/.php/.c/.cpp/.cs/.rs/.sh`)
are covered by pattern-based rules.

Each finding has a severity (Critical/Warning/Info) and a confidence
(High/Medium/Low) — use `--min-confidence high` if you only want the
high-signal results ("honest truth first").

## Layout

```
file_diff_wizard.py      # CLI entry point
wizard/
  scanner.py              # file discovery / project walking
  diff_analyzer.py        # file/dir/git diff comparison
  bug_rules.py            # regex + AST-based bug detection rules
  summarizer.py           # loc/function/class/complexity summary
  report.py               # text / JSON / HTML report rendering
```

## Running the tests

```bash
python -m pip install pytest
python -m pytest
```

CI runs the suite on Linux, macOS and Windows, and also audits the tool's own
source, failing on any Critical finding.

## Extending

Add a new rule to `REGEX_RULES` in `wizard/bug_rules.py` (pattern, category,
severity, message, suggestion, confidence). Set `code_only=True` if the rule
should skip comments and strings. For Python-specific checks that
need real syntax awareness, add a `visit_*` method to `_PyVisitor` in the same
file.

## Contributing

MIT licensed — fork it, modify it, use it in your own projects, no need to
ask. PRs and issues are welcome.

Ideas for enhancement: more language-specific rule sets, a `pyproject.toml`
config file for tuning severities/confidence per project, pre-commit hook
integration, an optional LLM-backed suggestion mode behind a flag (keeping the
current stdlib-only path as the default).

## Notes

- This is a static, local heuristic tool — not a replacement for `semgrep`,
  `bandit`, `eslint`, etc. It's intentionally dependency-free and fast for a
  first-pass audit; false positives are possible, especially on the
  regex-based (non-Python) rules. Confidence levels are there to help you
  triage.
- No LLM/network calls are made anywhere in this tool.
