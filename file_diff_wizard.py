#!/usr/bin/env python3
"""
File Diff Wizard — a project audit tool.

Scans files or a project directory and produces a consolidated report covering:
  - Diff analysis (file-vs-file, dir-vs-dir, or git working-tree/staged changes)
  - Static bug/anti-pattern detection (security, logic, style, maintenance)
  - Structural summary (loc, functions, classes, rough complexity)
  - A suggestion list for the issues found

Pure standard library — no install step, no API keys required.

Examples:
  ./file_diff_wizard.py app.py utils.py              # audit up to 4 files
  ./file_diff_wizard.py ./myproject                  # scan a whole project directory
  ./file_diff_wizard.py old.py new.py --diff         # compare two file versions
  ./file_diff_wizard.py ./myproject --git            # diff working tree (incl. new files) vs HEAD
  ./file_diff_wizard.py ./myproject --git --staged   # diff staged changes vs HEAD
  ./file_diff_wizard.py ./myproject --format html --output report.html
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from wizard import bug_rules, diff_analyzer, report, scanner, summarizer


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except (IsADirectoryError, FileNotFoundError, PermissionError) as e:
        print(f"warning: could not read {path}: {e}", file=sys.stderr)
        return None


def analyze_files(files):
    all_issues = []
    proj_summary = summarizer.ProjectSummary()
    for path in files:
        text = read_text(path)
        if text is None:
            continue
        ext = os.path.splitext(path)[1].lower()
        lang = scanner.language_of(path)
        all_issues.extend(bug_rules.analyze_file(path, text, ext))
        proj_summary.files.append(summarizer.summarize_file(path, text, lang))
    return all_issues, proj_summary


EXIT_OK, EXIT_ERROR, EXIT_CRITICAL = 0, 1, 2


class _ArgParser(argparse.ArgumentParser):
    """argparse exits with 2 on bad arguments, which would collide with the
    "Critical issue found" exit code. Use 1 for every usage error instead."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(EXIT_ERROR, f"{self.prog}: error: {message}\n")


def build_arg_parser():
    p = _ArgParser(
        prog="file_diff_wizard.py",
        description="Audit wizard: diff, summarize, find bugs, and suggest fixes for source files/projects.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("paths", nargs="+", help="File(s) (max 4 by default) or a single project directory.")
    p.add_argument("--diff", action="store_true",
                   help="Treat exactly two paths as a before/after comparison (files or directories).")
    p.add_argument("--git", action="store_true",
                   help="Diff the given repo path's working tree against HEAD using git.")
    p.add_argument("--staged", action="store_true", help="With --git, diff staged changes instead of the working tree.")
    p.add_argument("--no-untracked", action="store_true",
                   help="With --git, leave out new files that haven't been added to git yet.")
    p.add_argument("--all-lines", action="store_true",
                   help="With --diff/--git, report issues anywhere in the changed files, not only on changed lines.")
    p.add_argument("--show-diff", action="store_true",
                   help="With --diff/--git, print the line-by-line diff in text output.")
    p.add_argument("--format", choices=["text", "json", "html"], default="text", help="Output format (default: text).")
    p.add_argument("--output", metavar="PATH", help="Write the report to a file instead of stdout.")
    p.add_argument("--max-files", type=int, default=200, help="Cap files analyzed in a directory scan (default: 200).")
    p.add_argument("--force", action="store_true", help="Allow more than 4 explicitly-listed files.")
    p.add_argument("--min-severity", choices=["critical", "warning", "info"], default="info",
                   help="Only show issues at or above this severity (default: info = show all).")
    p.add_argument("--min-confidence", choices=["high", "medium", "low"], default="low",
                   help="Only show issues at or above this confidence (default: low = show all).")
    p.add_argument("--top", type=int, default=5, help="Number of top-priority issues to highlight (default: 5).")
    p.add_argument("--details", action="store_true", help="Include full per-issue detail in text output (with code snippets).")
    return p


def main(argv=None):
    # Windows consoles often use a legacy code page that can't print the report's
    # box-drawing characters and icons; replace them instead of crashing.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass

    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.staged and not args.git:
        parser.error("--staged only works together with --git.")
    if args.git and args.diff:
        parser.error("--git and --diff can't be used together.")
    if args.no_untracked and not args.git:
        parser.error("--no-untracked only works together with --git.")
    if (args.all_lines or args.show_diff) and not (args.git or args.diff):
        parser.error("--all-lines and --show-diff only work together with --diff or --git.")

    min_severity = args.min_severity.capitalize()
    min_confidence = args.min_confidence.capitalize()

    diff_result = None
    warnings = []

    if args.git:
        if len(args.paths) != 1:
            parser.error("--git takes exactly one path (the repository or a folder inside it).")
        try:
            diff_result = diff_analyzer.diff_git(args.paths[0], staged=args.staged,
                                                 include_untracked=not args.no_untracked)
        except RuntimeError as e:
            print(f"error: {e}", file=sys.stderr)
            return EXIT_ERROR
    elif args.diff:
        if len(args.paths) != 2:
            parser.error("--diff requires exactly two paths (before and after).")
        a, b = args.paths
        for path in (a, b):
            if not os.path.exists(path):
                parser.error(f"path not found: {path}")
        if os.path.isdir(a) and os.path.isdir(b):
            diff_result = diff_analyzer.diff_directories(a, b)
        elif os.path.isfile(a) and os.path.isfile(b):
            diff_result = diff_analyzer.diff_files(a, b)
        else:
            parser.error("--diff needs two files or two directories, not one of each.")
    else:
        files, w = scanner.resolve_targets(args.paths, max_files=args.max_files, force=args.force)
        warnings.extend(w)

    changed_lines = None
    if diff_result is not None:
        # Only analyze files that changed and still exist, not the whole project.
        files = [fd.after_path_on_disk for fd in diff_result.file_diffs
                 if fd.after_path_on_disk and scanner.is_source_file(fd.after_path_on_disk)]
        if len(files) > args.max_files:
            warnings.append(f"{len(files)} changed source files; analyzing the first {args.max_files} "
                            f"(use --max-files to raise this).")
            files = files[:args.max_files]
        if not args.all_lines:
            changed_lines = diff_result.changed_lines_by_path()

    if not files and diff_result is None:
        for w in warnings:
            print(f"note: {w}", file=sys.stderr)
        print("error: no source files found to analyze.", file=sys.stderr)
        return EXIT_ERROR

    issues, proj_summary = analyze_files(files)

    hidden = 0
    if changed_lines is not None:
        kept = [i for i in issues if i.line in changed_lines.get(os.path.abspath(i.file), ())]
        hidden = len(issues) - len(kept)
        issues = kept

    data = report.build_report_data(
        files=files, issues=issues, project_summary=proj_summary, diff_result=diff_result,
        top_n=args.top, min_severity=min_severity, min_confidence=min_confidence, warnings=warnings,
        hidden_unchanged=hidden,
    )

    if args.format == "json":
        output = report.render_json(data)
    elif args.format == "html":
        output = report.render_html(data)
    else:
        output = report.render_text(data, show_snippets=args.details, show_diff=args.show_diff)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(output)
        print(f"Report written to {args.output}")
    else:
        print(output)

    has_critical = data["counts"]["Critical"] > 0
    return EXIT_CRITICAL if has_critical else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
