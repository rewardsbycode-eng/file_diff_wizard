"""Diff comparison: two files, two directories, or a git working tree vs HEAD."""

import difflib
import os
import subprocess
from dataclasses import dataclass, field


@dataclass
class FileDiff:
    path_before: str
    path_after: str
    added: int = 0
    removed: int = 0
    unified: str = ""
    status: str = "modified"  # modified | added | removed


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


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines(keepends=True)
    except (IsADirectoryError, FileNotFoundError):
        return []


def diff_two_files(path_a, path_b):
    a_lines = _read(path_a)
    b_lines = _read(path_b)
    diff_lines = list(difflib.unified_diff(a_lines, b_lines, fromfile=path_a, tofile=path_b))
    added = sum(1 for l in diff_lines if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in diff_lines if l.startswith("-") and not l.startswith("---"))
    return FileDiff(path_before=path_a, path_after=path_b, added=added, removed=removed,
                     unified="".join(diff_lines))


def diff_files(path_a, path_b):
    fd = diff_two_files(path_a, path_b)
    return DiffResult(mode="file-vs-file", file_diffs=[fd])


def diff_directories(dir_a, dir_b):
    def rel_files(root):
        out = {}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules", "__pycache__")]
            for fname in filenames:
                full = os.path.join(dirpath, fname)
                out[os.path.relpath(full, root)] = full
        return out

    a_files = rel_files(dir_a)
    b_files = rel_files(dir_b)
    all_rel = sorted(set(a_files) | set(b_files))

    result = DiffResult(mode="dir-vs-dir")
    for rel in all_rel:
        in_a, in_b = rel in a_files, rel in b_files
        if in_a and in_b:
            fd = diff_two_files(a_files[rel], b_files[rel])
            if fd.added or fd.removed:
                result.file_diffs.append(fd)
        elif in_b:
            fd = diff_two_files(os.devnull, b_files[rel])
            fd.status = "added"
            fd.path_before = rel
            result.file_diffs.append(fd)
        else:
            fd = diff_two_files(a_files[rel], os.devnull)
            fd.status = "removed"
            fd.path_after = rel
            result.file_diffs.append(fd)
    return result


def diff_git(repo_path, staged=False):
    """Diff the working tree (or staged changes) against HEAD using the system git binary."""
    cmd = ["git", "-C", repo_path, "diff", "--numstat"]
    if staged:
        cmd.insert(3, "--staged")
    try:
        numstat = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        raise RuntimeError(f"git diff failed: {e}")

    result = DiffResult(mode="git-staged" if staged else "git-worktree")
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added_s, removed_s, path = parts
        added = int(added_s) if added_s.isdigit() else 0
        removed = int(removed_s) if removed_s.isdigit() else 0
        full_path = os.path.join(repo_path, path)
        unified = ""
        try:
            diff_cmd = ["git", "-C", repo_path, "diff"]
            if staged:
                diff_cmd.append("--staged")
            diff_cmd.append("--")
            diff_cmd.append(path)
            unified = subprocess.run(diff_cmd, capture_output=True, text=True, check=True).stdout
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
        result.file_diffs.append(FileDiff(
            path_before=path, path_after=path, added=added, removed=removed, unified=unified,
        ))
    return result
