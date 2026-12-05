"""Consolidated report rendering: terminal text, JSON, or self-contained HTML."""

import json
from datetime import datetime

from .bug_rules import CRITICAL, WARNING, INFO, SEVERITY_ORDER, CONFIDENCE_ORDER

SEVERITY_ICON = {CRITICAL: "⚠️", WARNING: "△", INFO: "ℹ️"}


def _sorted_issues(issues, min_severity="Info", min_confidence="Low"):
    sev_floor = SEVERITY_ORDER.get(min_severity, 2)
    conf_floor = CONFIDENCE_ORDER.get(min_confidence, 2)
    filtered = [
        i for i in issues
        if SEVERITY_ORDER.get(i.severity, 2) <= sev_floor
        and CONFIDENCE_ORDER.get(i.confidence, 2) <= conf_floor
    ]
    return sorted(filtered, key=lambda i: (SEVERITY_ORDER.get(i.severity, 2), i.file, i.line))


def _counts(issues):
    return {
        CRITICAL: sum(1 for i in issues if i.severity == CRITICAL),
        WARNING: sum(1 for i in issues if i.severity == WARNING),
        INFO: sum(1 for i in issues if i.severity == INFO),
    }


def build_report_data(files, issues, project_summary, diff_result=None, top_n=5,
                       min_severity="Info", min_confidence="Low", warnings=None, hidden_unchanged=0):
    sorted_issues = _sorted_issues(issues, min_severity, min_confidence)
    counts = _counts(sorted_issues)

    suggestions = []
    seen = set()
    for issue in sorted_issues:
        if issue.suggestion not in seen:
            seen.add(issue.suggestion)
            suggestions.append(issue.suggestion)

    data = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "files_scanned": len(files),
        "files": files,
        "warnings": warnings or [],
        "summary": {
            "total_lines": project_summary.total_lines,
            "code_lines": project_summary.total_code_lines,
            "functions": project_summary.total_functions,
            "classes": project_summary.total_classes,
            "complexity": project_summary.total_complexity,
            "languages": project_summary.languages,
        },
        "bugs_found": len(sorted_issues),
        "counts": counts,
        "top_priorities": [
            {
                "severity": i.severity, "file": i.file, "line": i.line,
                "category": i.category, "message": i.message,
                "suggestion": i.suggestion, "confidence": i.confidence,
            }
            for i in sorted_issues[:top_n]
        ],
        "issues": [
            {
                "severity": i.severity, "file": i.file, "line": i.line,
                "category": i.category, "message": i.message,
                "suggestion": i.suggestion, "alternative": i.alternative,
                "confidence": i.confidence, "snippet": i.snippet,
            }
            for i in sorted_issues
        ],
        "suggestions": suggestions[:10],
    }

    if diff_result is not None:
        data["diff"] = {
            "mode": diff_result.mode,
            "added": diff_result.added,
            "removed": diff_result.removed,
            "net": diff_result.net,
            "files_changed": len(diff_result.file_diffs),
            # Issues dropped because they sit on lines this diff didn't touch (0 with --all-lines).
            "issues_on_unchanged_lines": hidden_unchanged,
            "files": [
                {
                    "path": fd.path_after if fd.status != "removed" else fd.path_before,
                    "path_before": fd.path_before,
                    "status": fd.status,
                    "added": fd.added,
                    "removed": fd.removed,
                    "changed_lines": sorted(fd.changed_lines),
                    "unified": fd.unified,
                }
                for fd in diff_result.file_diffs
            ],
        }
    return data


def render_text(data, show_snippets=False, show_diff=False):
    lines = []
    W = 63
    lines.append("=" * W)
    lines.append("  PROJECT AUDIT REPORT".center(W))
    lines.append("=" * W)
    lines.append("")
    lines.append(f"FILES SCANNED: {data['files_scanned']}")
    if "diff" in data:
        lines.append(f"COMPARISON MODE: {data['diff']['mode']}")
    lines.append("")

    if data["warnings"]:
        for w in data["warnings"]:
            lines.append(f"NOTE: {w}")
        lines.append("")

    s = data["summary"]
    lines.append("SUMMARY:")
    if "diff" in data:
        d = data["diff"]
        lines.append(f"- Files changed: {d['files_changed']}")
        lines.append(f"- Lines added: {d['added']}")
        lines.append(f"- Lines removed: {d['removed']}")
        sign = "+" if d["net"] >= 0 else ""
        lines.append(f"- Net change: {sign}{d['net']} lines")
        lines.append("")
        if d["files"]:
            lines.append("CHANGED FILES:")
            for f in d["files"]:
                name = f["path"]
                if f["status"] == "renamed":
                    name = f"{f['path_before']} -> {f['path']}"
                lines.append(f"  {f['status']:<9} +{f['added']:<5} -{f['removed']:<5} {name}")
            lines.append("")
        else:
            lines.append("No changes found.")
            lines.append("")
    lines.append(f"- Total lines: {s['total_lines']} ({s['code_lines']} code)")
    lines.append(f"- Functions: {s['functions']}  Classes: {s['classes']}")
    lines.append(f"- Rough complexity score: {s['complexity']}")
    if s["languages"]:
        lang_str = ", ".join(f"{k}: {v}" for k, v in sorted(s["languages"].items(), key=lambda x: -x[1]))
        lines.append(f"- Languages: {lang_str}")
    lines.append("")

    c = data["counts"]
    scope = " (on changed lines)" if "diff" in data and data["diff"]["issues_on_unchanged_lines"] else ""
    lines.append(f"BUGS FOUND{scope}: {data['bugs_found']}")
    lines.append(f"├─ Critical: {c[CRITICAL]}")
    lines.append(f"├─ Warning:  {c[WARNING]}")
    lines.append(f"└─ Info:     {c[INFO]}")
    if "diff" in data and data["diff"]["issues_on_unchanged_lines"]:
        lines.append(f"({data['diff']['issues_on_unchanged_lines']} more in unchanged lines of these files; "
                     f"use --all-lines to include them)")
    lines.append("")

    if data["top_priorities"]:
        lines.append("TOP PRIORITIES:")
        for idx, i in enumerate(data["top_priorities"], 1):
            icon = SEVERITY_ICON.get(i["severity"], "")
            lines.append(f"{idx}. {icon} [{i['severity']}] {i['message']}")
            lines.append(f"   Location: {i['file']}:{i['line']}  (confidence: {i['confidence']})")
        lines.append("")

    if data["suggestions"]:
        lines.append("SUGGESTIONS:")
        for sug in data["suggestions"]:
            lines.append(f"- {sug}")
        lines.append("")

    if show_snippets:
        lines.append("-" * W)
        lines.append("DETAILED FINDINGS:")
        for i in data["issues"]:
            lines.append("")
            lines.append(f"Issue: [{i['category']}] {i['message']}")
            lines.append(f"Location: {i['file']}:{i['line']}")
            lines.append(f"Severity: {i['severity']}")
            lines.append(f"Fix Suggestion: {i['suggestion']}")
            if i["alternative"]:
                lines.append(f"Alternative: {i['alternative']}")
            lines.append(f"Confidence: {i['confidence']}")
            if i["snippet"]:
                lines.append("  " + i["snippet"].replace("\n", "\n  "))
        lines.append("")

    if show_diff and "diff" in data and data["diff"]["files"]:
        lines.append("-" * W)
        lines.append("DIFF:")
        for f in data["diff"]["files"]:
            lines.append("")
            lines.append(f["unified"].rstrip("\n") or f"(no text diff for {f['path']}: {f['status']})")
        lines.append("")

    lines.append("=" * W)
    return "\n".join(lines)


def render_json(data):
    return json.dumps(data, indent=2)


_HTML_TEMPLATE = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Project Audit Report</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{ font-family: -apple-system, Segoe UI, sans-serif; max-width: 900px; margin: 2rem auto; padding: 0 1rem;
          background: Canvas; color: CanvasText; }}
  h1 {{ font-size: 1.4rem; }}
  .meta {{ color: GrayText; font-size: 0.85rem; margin-bottom: 1.5rem; }}
  .cards {{ display: flex; gap: 1rem; flex-wrap: wrap; margin-bottom: 1.5rem; }}
  .card {{ border: 1px solid color-mix(in srgb, CanvasText 20%, transparent); border-radius: 8px;
           padding: 0.75rem 1rem; min-width: 120px; }}
  .card .n {{ font-size: 1.6rem; font-weight: 700; }}
  .Critical {{ color: #d64545; }}
  .Warning {{ color: #c9891a; }}
  .Info {{ color: #3574c9; }}
  table {{ border-collapse: collapse; width: 100%; margin-bottom: 1.5rem; }}
  th, td {{ text-align: left; padding: 0.4rem 0.6rem; border-bottom: 1px solid color-mix(in srgb, CanvasText 15%, transparent); font-size: 0.9rem; vertical-align: top; }}
  th {{ color: GrayText; font-weight: 600; }}
  code {{ background: color-mix(in srgb, CanvasText 8%, transparent); padding: 0.1rem 0.3rem; border-radius: 4px; }}
  ul {{ padding-left: 1.2rem; }}
  .badge {{ display: inline-block; padding: 0.1rem 0.5rem; border-radius: 999px; font-size: 0.75rem; font-weight: 600; }}
  .badge.Critical {{ background: color-mix(in srgb, #d64545 20%, transparent); }}
  .badge.Warning {{ background: color-mix(in srgb, #c9891a 20%, transparent); }}
  .badge.Info {{ background: color-mix(in srgb, #3574c9 20%, transparent); }}
  details {{ margin-bottom: 0.5rem; }}
  summary {{ cursor: pointer; font-family: ui-monospace, monospace; font-size: 0.85rem; }}
  pre.diff {{ overflow-x: auto; font-size: 0.8rem; padding: 0.5rem; border-radius: 6px;
             background: color-mix(in srgb, CanvasText 5%, transparent); }}
  pre.diff .add {{ background: color-mix(in srgb, #2da44e 22%, transparent); display: block; }}
  pre.diff .del {{ background: color-mix(in srgb, #d64545 22%, transparent); display: block; }}
  pre.diff .hunk {{ color: GrayText; display: block; }}
  pre.diff .ctx {{ display: block; }}
  .note {{ color: GrayText; font-size: 0.85rem; }}
</style>
</head>
<body>
<h1>Project Audit Report</h1>
<div class="meta">Generated {generated_at} &middot; {files_scanned} file(s) scanned{diff_mode}</div>

<div class="cards">
  <div class="card"><div class="n">{bugs_found}</div>Issues found</div>
  <div class="card Critical"><div class="n">{n_critical}</div>Critical</div>
  <div class="card Warning"><div class="n">{n_warning}</div>Warning</div>
  <div class="card Info"><div class="n">{n_info}</div>Info</div>
  {diff_cards}
</div>

{scope_note}
{changed_files}
<h2>Top priorities</h2>
{top_rows}

<h2>Suggestions</h2>
<ul>{suggestion_items}</ul>

<h2>All findings</h2>
<table>
<tr><th>Severity</th><th>File</th><th>Line</th><th>Category</th><th>Message</th><th>Suggestion</th><th>Confidence</th></tr>
{all_rows}
</table>

</body>
</html>
"""


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def render_html(data):
    c = data["counts"]
    diff_mode = f" &middot; diff mode: {_esc(data['diff']['mode'])}" if "diff" in data else ""
    diff_cards = ""
    if "diff" in data:
        d = data["diff"]
        diff_cards = (
            f'<div class="card"><div class="n">+{d["added"]}/-{d["removed"]}</div>Lines changed</div>'
            f'<div class="card"><div class="n">{d["files_changed"]}</div>Files changed</div>'
        )

    top_rows = "<ol>" + "".join(
        f'<li><span class="badge {i["severity"]}">{i["severity"]}</span> '
        f'{_esc(i["message"])} &mdash; <code>{_esc(i["file"])}:{i["line"]}</code></li>'
        for i in data["top_priorities"]
    ) + "</ol>" if data["top_priorities"] else "<p>None.</p>"

    scope_note = ""
    changed_files = ""
    if "diff" in data:
        hidden = data["diff"]["issues_on_unchanged_lines"]
        if hidden:
            scope_note = (f'<p class="note">Showing issues on changed lines only. {hidden} more in unchanged '
                          f'lines of these files (run with --all-lines to include them).</p>')
        blocks = []
        for f in data["diff"]["files"]:
            body = []
            for ln in f["unified"].splitlines():
                cls = ("hunk" if ln.startswith("@@") else
                       "" if ln.startswith(("+++", "---")) else
                       "add" if ln.startswith("+") else "del" if ln.startswith("-") else "")
                body.append(f'<span class="{cls or "ctx"}">{_esc(ln) or " "}</span>')
            blocks.append(
                f'<details><summary>{_esc(f["status"])} +{f["added"]} -{f["removed"]} '
                f'{_esc(f["path"])}</summary><pre class="diff">{"".join(body) or "(no text diff)"}</pre></details>'
            )
        changed_files = "<h2>Changed files</h2>" + ("".join(blocks) or "<p>No changes found.</p>")

    suggestion_items = "".join(f"<li>{_esc(s)}</li>" for s in data["suggestions"]) or "<li>None.</li>"

    all_rows = "".join(
        f'<tr><td><span class="badge {i["severity"]}">{i["severity"]}</span></td>'
        f'<td><code>{_esc(i["file"])}</code></td><td>{i["line"]}</td>'
        f'<td>{_esc(i["category"])}</td><td>{_esc(i["message"])}</td>'
        f'<td>{_esc(i["suggestion"])}</td><td>{i["confidence"]}</td></tr>'
        for i in data["issues"]
    )

    return _HTML_TEMPLATE.format(
        generated_at=_esc(data["generated_at"]),
        files_scanned=data["files_scanned"],
        diff_mode=diff_mode,
        bugs_found=data["bugs_found"],
        n_critical=c[CRITICAL], n_warning=c[WARNING], n_info=c[INFO],
        diff_cards=diff_cards,
        scope_note=scope_note,
        changed_files=changed_files,
        top_rows=top_rows,
        suggestion_items=suggestion_items,
        all_rows=all_rows or '<tr><td colspan="7">No issues found.</td></tr>',
    )
