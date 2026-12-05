"""File discovery: turns CLI paths into a flat list of source files to analyze."""

import os

SKIP_DIRS = {
    ".git", "node_modules", "venv", ".venv", "__pycache__", "dist", "build",
    ".idea", ".vscode", ".next", "target", "vendor", ".mypy_cache", ".pytest_cache",
    "coverage", ".tox",
}


def _skip_dir(name):
    return name in SKIP_DIRS or name.startswith(".git") or name.endswith(".egg-info")

# extension -> language label, used by the summarizer/bug rules to pick checks
LANGUAGES = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java", ".go": "Go",
    ".rb": "Ruby", ".php": "PHP", ".c": "C", ".h": "C", ".cpp": "C++", ".hpp": "C++",
    ".cs": "C#", ".rs": "Rust", ".sh": "Shell", ".bash": "Shell",
}


def is_source_file(path):
    return os.path.splitext(path)[1].lower() in LANGUAGES


def language_of(path):
    return LANGUAGES.get(os.path.splitext(path)[1].lower(), "Unknown")


def walk_project(root, max_files=200):
    """Recursively collect source files under root, skipping noisy directories.

    Returns (files, truncated) where truncated is True only if more than
    max_files source files exist.
    """
    collected = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not _skip_dir(d))
        for fname in sorted(filenames):
            full = os.path.join(dirpath, fname)
            if is_source_file(full):
                if len(collected) >= max_files:
                    return collected, True
                collected.append(full)
    return collected, False


def resolve_targets(paths, max_files=200, max_explicit_files=4, force=False):
    """Expand CLI-provided paths into a list of files to analyze.

    - A directory is walked recursively (capped at max_files).
    - Explicit file lists are capped at max_explicit_files unless force=True.
    Returns (files, warnings).
    """
    warnings = []
    files = []
    for p in paths:
        if os.path.isdir(p):
            found, truncated = walk_project(p, max_files=max_files)
            if truncated:
                warnings.append(f"Directory scan capped at {max_files} files under '{p}' "
                                 f"(use --max-files to raise this).")
            files.extend(found)
        elif os.path.isfile(p):
            files.append(p)
        else:
            warnings.append(f"Path not found, skipping: {p}")

    # de-dup while preserving order
    seen = set()
    unique = []
    for f in files:
        rf = os.path.abspath(f)
        if rf not in seen:
            seen.add(rf)
            unique.append(f)

    explicit_mode = not any(os.path.isdir(p) for p in paths)
    if explicit_mode and not force and len(unique) > max_explicit_files:
        warnings.append(f"{len(unique)} files given; analyzing the first "
                        f"{max_explicit_files} (use --force to analyze all).")
        unique = unique[:max_explicit_files]
    return unique, warnings
