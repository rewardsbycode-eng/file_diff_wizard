"""Produces a concise per-file and aggregate summary (loc, structure, rough complexity)."""

import ast
import os
import re
from dataclasses import dataclass, field

from .masking import mask_code

# && and || are not word characters, so they must sit outside the \b...\b group.
BRANCH_KEYWORDS = re.compile(r"\b(?:if|elif|for|while|case|catch|except)\b|&&|\|\|")
# Control-flow keywords that look like "name(...) {" but are not function definitions.
_NOT_A_FUNC = r"(?!(?:if|for|while|switch|catch|with|return|else|do)\b)"
_JS_FUNC = re.compile(r"\bfunction\b\s*\*?\s*\w*\s*\(|=>\s*\{|(?<![\w$.])" + _NOT_A_FUNC + r"[A-Za-z_$][\w$]*\s*\([^)]*\)\s*\{")

FUNC_PATTERNS = {
    "Python": re.compile(r"^\s*(async\s+)?def\s+\w+\s*\("),
    "JavaScript": _JS_FUNC,
    "TypeScript": _JS_FUNC,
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


_PY_BRANCH_NODES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp,
                    ast.comprehension, ast.Assert) + ((ast.match_case,) if hasattr(ast, "match_case") else ())


def _python_structure(text):
    """Exact function/class/complexity counts from the syntax tree, or None if it won't parse."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    functions = classes = complexity = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions += 1
        elif isinstance(node, ast.ClassDef):
            classes += 1
        elif isinstance(node, _PY_BRANCH_NODES):
            complexity += 1
        elif isinstance(node, ast.BoolOp):
            complexity += len(node.values) - 1
    return functions, classes, complexity


def summarize_file(path, text, language):
    lines = text.splitlines()
    fs = FileSummary(path=path, language=language, total_lines=len(lines))
    func_re = FUNC_PATTERNS.get(language)
    class_re = CLASS_PATTERNS.get(language)
    comment_prefixes = COMMENT_PREFIX.get(language, ())
    # Count structure on code with comments/strings blanked, so "if" in a comment doesn't count.
    masked_lines = mask_code(text, os.path.splitext(path)[1].lower()).splitlines()

    for line, masked in zip(lines, masked_lines):
        stripped = line.strip()
        if not stripped:
            fs.blank_lines += 1
            continue
        if comment_prefixes and stripped.startswith(comment_prefixes):
            fs.comment_lines += 1
        else:
            fs.code_lines += 1
        if func_re and func_re.search(masked):
            fs.functions += 1
        if class_re and class_re.search(masked):
            fs.classes += 1
        fs.complexity += len(BRANCH_KEYWORDS.findall(masked))

    if language == "Python":
        exact = _python_structure(text)
        if exact is not None:
            fs.functions, fs.classes, fs.complexity = exact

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
