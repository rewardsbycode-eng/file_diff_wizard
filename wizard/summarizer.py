"""Produces a concise per-file and aggregate summary (loc, structure, rough complexity)."""

import re
from dataclasses import dataclass, field

BRANCH_KEYWORDS = re.compile(r"\b(if|elif|else if|for|while|case|catch|except|&&|\|\|)\b")

FUNC_PATTERNS = {
    "Python": re.compile(r"^\s*def\s+\w+\s*\("),
    "JavaScript": re.compile(r"\bfunction\s+\w*\s*\(|=>\s*\{|\w+\s*\([^)]*\)\s*\{"),
    "TypeScript": re.compile(r"\bfunction\s+\w*\s*\(|=>\s*\{|\w+\s*\([^)]*\)\s*\{"),
    "Java": re.compile(r"\b(public|private|protected|static)\b.*\([^)]*\)\s*\{"),
    "Go": re.compile(r"^\s*func\s+"),
    "Ruby": re.compile(r"^\s*def\s+\w+"),
}
CLASS_PATTERNS = {
    "Python": re.compile(r"^\s*class\s+\w+"),
    "JavaScript": re.compile(r"^\s*class\s+\w+"),
    "TypeScript": re.compile(r"^\s*(export\s+)?class\s+\w+"),
    "Java": re.compile(r"^\s*(public\s+)?(final\s+)?class\s+\w+"),
    "Go": re.compile(r"^\s*type\s+\w+\s+struct"),
    "Ruby": re.compile(r"^\s*class\s+\w+"),
}
COMMENT_PREFIX = {
    "Python": ("#",), "Shell": ("#",), "Ruby": ("#",),
    "JavaScript": ("//",), "TypeScript": ("//",), "Java": ("//",),
    "Go": ("//",), "C": ("//",), "C++": ("//",), "C#": ("//",), "Rust": ("//",),
    "PHP": ("//", "#"),
}


@dataclass
class FileSummary:
    path: str
    language: str
    total_lines: int = 0
    blank_lines: int = 0
    comment_lines: int = 0
    code_lines: int = 0
    functions: int = 0
    classes: int = 0
    complexity: int = 0


def summarize_file(path, text, language):
    lines = text.splitlines()
    fs = FileSummary(path=path, language=language, total_lines=len(lines))
    func_re = FUNC_PATTERNS.get(language)
    class_re = CLASS_PATTERNS.get(language)
    comment_prefixes = COMMENT_PREFIX.get(language, ())

    for line in lines:
        stripped = line.strip()
        if not stripped:
            fs.blank_lines += 1
            continue
        if comment_prefixes and stripped.startswith(comment_prefixes):
            fs.comment_lines += 1
        else:
            fs.code_lines += 1
        if func_re and func_re.search(line):
            fs.functions += 1
        if class_re and class_re.search(line):
            fs.classes += 1
        fs.complexity += len(BRANCH_KEYWORDS.findall(line))

    return fs


@dataclass
class ProjectSummary:
    files: list = field(default_factory=list)

    @property
    def total_lines(self):
        return sum(f.total_lines for f in self.files)

    @property
    def total_code_lines(self):
        return sum(f.code_lines for f in self.files)

    @property
    def total_functions(self):
        return sum(f.functions for f in self.files)

    @property
    def total_classes(self):
        return sum(f.classes for f in self.files)

    @property
    def total_complexity(self):
        return sum(f.complexity for f in self.files)

    @property
    def languages(self):
        langs = {}
        for f in self.files:
            langs[f.language] = langs.get(f.language, 0) + 1
        return langs
