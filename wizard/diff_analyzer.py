"""Diff comparison: two files, two directories, or a git working tree / staged changes vs HEAD."""

import difflib
import filecmp
import os
import re
import subprocess
from dataclasses import dataclass, field

from .scanner import _skip_dir

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


@dataclass
class FileDiff:
    path_before: str
    path_after: str
    added: int = 0
    removed: int = 0
    unified: str = ""
    status: str = "modified"  # modified | added | removed | renamed | binary
    changed_lines: set = field(default_factory=set)  # line numbers in the "after" file
    after_path_on_disk: str = ""  # where the "after" version can be read, if it exists


@dataclass
class DiffResult:
    mode: str
    file_diffs: list = field(default_factory=list)

    @property
    def added(self):
        return sum(fd.added for fd in self.file_diffs)

    @property
    def removed(self):
        return sum(fd.removed for fd in self.file_diffs)

    @property
    def net(self):
        return self.added - self.removed

    def changed_lines_by_path(self):
        """Map absolute "after" path -> set of changed line numbers (only files that still exist)."""
        out = {}
        for fd in self.file_diffs:
            if fd.after_path_on_disk:
                out[os.path.abspath(fd.after_path_on_disk)] = fd.changed_lines
        return out


def parse_unified(unified):
    """Return (added, removed, changed_lines) for a unified diff of one file."""
    added = removed = 0
    changed = set()
    new_line = None
    for line in unified.splitlines():
        m = _HUNK.match(line)
        if m:
            new_line = int(m.group(1))
            continue
        if new_line is None:
            continue  # file headers before the first hunk
        if line.startswith("+"):
            added += 1
            changed.add(new_line)
            new_line += 1
        elif line.startswith("-"):
            removed += 1
        elif line.startswith("\\"):
            pass  # "\ No newline at end of file"
        else:
            new_line += 1
    return added, removed, changed


MAX_TEXT_BYTES = 2_000_000  # bigger files are reported as changed but not diffed line by line


def _looks_binary(path):
    try:
        if os.path.getsize(path) > MAX_TEXT_BYTES:
            return True
        with open(path, "rb") as fh:
            return b"\0" in fh.read(8192)
    except OSError:
        return False


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines(keepends=True)
    except (IsADirectoryError, FileNotFoundError, PermissionError):
        return []


def _ensure_newlines(lines):
    # difflib glues a last line without "\n" onto the next diff line; normalise it.
    if lines and not lines[-1].endswith("\n"):
        lines = lines[:-1] + [lines[-1] + "\n"]
    return lines


def diff_two_files(path_a, path_b, label_a=None, label_b=None):
    if _looks_binary(path_a) or _looks_binary(path_b):
        return FileDiff(path_before=label_a or path_a, path_after=label_b or path_b, status="binary",
                        after_path_on_disk=path_b if os.path.isfile(path_b) else "")
    a_lines = _ensure_newlines(_read(path_a))
    b_lines = _ensure_newlines(_read(path_b))
    unified = "".join(difflib.unified_diff(a_lines, b_lines,
                                           fromfile=label_a or path_a, tofile=label_b or path_b))
    added, removed, changed = parse_unified(unified)
    return FileDiff(path_before=label_a or path_a, path_after=label_b or path_b, added=added,
                    removed=removed, unified=unified, changed_lines=changed,
                    after_path_on_disk=path_b if os.path.isfile(path_b) else "")


def diff_files(path_a, path_b):
    fd = diff_two_files(path_a, path_b)
    return DiffResult(mode="file-vs-file", file_diffs=[fd] if (fd.added or fd.removed) else [])


def diff_directories(dir_a, dir_b):
    def rel_files(root):
        out = {}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not _skip_dir(d))
            for fname in filenames:
                full = os.path.join(dirpath, fname)
                out[os.path.relpath(full, root)] = full
        return out

    a_files = rel_files(dir_a)
    b_files = rel_files(dir_b)

    result = DiffResult(mode="dir-vs-dir")
    for rel in sorted(set(a_files) | set(b_files)):
        if rel in a_files and rel in b_files:
            fd = diff_two_files(a_files[rel], b_files[rel], rel, rel)
            fd.after_path_on_disk = b_files[rel]
            if fd.status == "binary":
                if _same_bytes(a_files[rel], b_files[rel]):
                    continue
                result.file_diffs.append(fd)
            elif fd.added or fd.removed:
                result.file_diffs.append(fd)
        elif rel in b_files:
            fd = diff_two_files(os.devnull, b_files[rel], "/dev/null", rel)
            fd.status = "added" if fd.status != "binary" else "binary"
            fd.after_path_on_disk = b_files[rel]
            result.file_diffs.append(fd)
        else:
            fd = diff_two_files(a_files[rel], os.devnull, rel, "/dev/null")
            fd.status = "removed" if fd.status != "binary" else "binary"
            fd.after_path_on_disk = ""
            result.file_diffs.append(fd)
    return result


def _same_bytes(a, b):
    return filecmp.cmp(a, b, shallow=False)


def _git(repo_path, *args):
    cmd = ["git", "-C", repo_path, "-c", "core.quotePath=false", *args]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=True).stdout
    except FileNotFoundError:
        raise RuntimeError("git is not installed or not on PATH")
    except subprocess.CalledProcessError as e:
        msg = (e.stderr or "").strip().splitlines()
        raise RuntimeError(f"git {args[0]} failed: {msg[-1] if msg else e}")


def diff_git(repo_path, staged=False, include_untracked=True):
    """Diff the working tree (or staged changes) against HEAD.

    Scoped to repo_path: when it is a subfolder of the repository, only changes
    under it are reported, with paths relative to it. In working-tree mode new
    untracked files (respecting .gitignore) are included as added files.
    """
    _git(repo_path, "rev-parse", "--is-inside-work-tree")
    has_head = True
    try:
        _git(repo_path, "rev-parse", "--verify", "-q", "HEAD")
    except RuntimeError:
        has_head = False  # brand-new repo with no commits yet

    base = ["diff", "--relative", "-M", "--no-color", "--no-ext-diff"]
    if staged:
        base.append("--staged")
    elif has_head:
        base.append("HEAD")  # tracked changes, staged or not
    raw = _git(repo_path, *base, "--name-status", "-z")

    result = DiffResult(mode="git-staged" if staged else "git-worktree")
    parts = raw.split("\0")
    i = 0
    while i < len(parts) and parts[i]:
        code = parts[i]
        if code[0] in "RC":
            old, new = parts[i + 1], parts[i + 2]
            i += 3
        else:
            old = new = parts[i + 1]
            i += 2
        unified = _git(repo_path, *base, "--", *([old, new] if old != new else [new]))
        added, removed, changed = parse_unified(unified)
        status = {"A": "added", "D": "removed", "R": "renamed", "C": "added"}.get(code[0], "modified")
        if "Binary files" in unified and not added and not removed:
            status = "binary"
        on_disk = os.path.join(repo_path, new)
        result.file_diffs.append(FileDiff(
            path_before=old, path_after=new, added=added, removed=removed, unified=unified,
            status=status, changed_lines=changed,
            after_path_on_disk=on_disk if code[0] != "D" and os.path.isfile(on_disk) else "",
        ))

    if include_untracked and not staged:
        untracked = _git(repo_path, "ls-files", "--others", "--exclude-standard", "-z")
        for rel in sorted(p for p in untracked.split("\0") if p):
            full = os.path.join(repo_path, rel)
            fd = diff_two_files(os.devnull, full, "/dev/null", rel)
            fd.status = "added" if fd.status != "binary" else "binary"
            fd.path_before = rel
            result.file_diffs.append(fd)
    return result
