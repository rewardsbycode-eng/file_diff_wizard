"""Bug/anti-pattern detection: regex rules (all languages) + AST rules (Python)."""

import ast
import re
from dataclasses import dataclass

from .masking import mask_code

CRITICAL, WARNING, INFO = "Critical", "Warning", "Info"
SEVERITY_ORDER = {CRITICAL: 0, WARNING: 1, INFO: 2}
CONFIDENCE_ORDER = {"High": 0, "Medium": 1, "Low": 2}


@dataclass
class Issue:
    file: str
    line: int
    category: str
    severity: str
    message: str
    suggestion: str
    alternative: str = ""
    confidence: str = "Medium"
    snippet: str = ""


@dataclass
class Rule:
    name: str
    pattern: str
    category: str
    severity: str
    message: str
    suggestion: str
    alternative: str = ""
    confidence: str = "Medium"
    extensions: tuple = ()  # empty = applies to all source files
    flags: int = 0
    code_only: bool = False  # True = ignore matches inside comments and string literals

    def __post_init__(self):
        self.regex = re.compile(self.pattern, self.flags)


REGEX_RULES = [
    Rule(
        name="hardcoded-secret",
        # Matches the keyword alone or as the end of a longer name (DB_PASSWORD,
        # client_secret, "apiKey": ...), assigned a literal of 8+ characters.
        pattern=r"""(?i)\b\w*?(api[_-]?key|secret|password|passwd|token|access[_-]?key)['"]?\s*[:=]\s*['"][A-Za-z0-9\-_/+=.!@#$%^&*~]{8,}['"]""",
        category="Security", severity=CRITICAL,
        message="Possible hardcoded credential/secret",
        suggestion="Move the value to an environment variable or secrets manager; never commit literal credentials.",
        alternative="os.environ['API_KEY'] (Python) / process.env.API_KEY (Node)",
        confidence="Medium",
    ),
    Rule(
        name="aws-access-key",
        pattern=r"\bAKIA[0-9A-Z]{16}\b",
        category="Security", severity=CRITICAL,
        message="AWS access key ID literal found in source",
        suggestion="Revoke this key immediately and load credentials via IAM roles or environment variables.",
        confidence="High",
    ),
    Rule(
        name="private-key-block",
        pattern=r"-----BEGIN (RSA|EC|DSA|OPENSSH|PGP)? ?PRIVATE KEY-----",
        category="Security", severity=CRITICAL,
        message="Private key material embedded in source",
        suggestion="Remove the key from source control, rotate it, and load it from a secure secrets store.",
        confidence="High",
    ),
    Rule(
        # JS/TS only (Python uses the AST check below). Excludes method calls
        # such as regex.exec(...) and child_process.exec(...).
        name="eval-usage-js",
        pattern=r"(?<![\w$.])(eval\s*\(|new\s+Function\s*\()",
        category="Security", severity=CRITICAL,
        message="Use of eval()/new Function() can allow arbitrary code execution",
        suggestion="Avoid eval/new Function on any input that could be influenced by a user; use JSON.parse or explicit parsing instead.",
        confidence="Medium",
        extensions=(".js", ".jsx", ".mjs", ".ts", ".tsx"),
        code_only=True,
    ),
    Rule(
        name="sql-string-concat",
        pattern=r"""(?i)(execute|query|cursor\.execute)\s*\(\s*(f?['"].*(SELECT|INSERT|UPDATE|DELETE).*['"]\s*(\+|%)|f['"].*\{)""",
        category="Security", severity=CRITICAL,
        message="Possible SQL injection via string concatenation/formatting",
        suggestion="Use parameterized queries (placeholders + a params tuple/list) instead of building SQL with string ops.",
        alternative='cursor.execute("SELECT * FROM t WHERE id = %s", (id,))',
        confidence="Medium",
    ),
    Rule(
        name="innerhtml-assignment",
        pattern=r"\.innerHTML\s*=",
        category="Security", severity=WARNING,
        message="Direct innerHTML assignment can enable XSS if the value is not sanitized",
        suggestion="Use textContent for plain text, or sanitize HTML (e.g. DOMPurify) before assigning innerHTML.",
        confidence="Low",
        extensions=(".js", ".jsx", ".mjs", ".ts", ".tsx"),
        code_only=True,
    ),
    Rule(
        name="console-debug",
        pattern=r"\bconsole\.(log|debug)\s*\(",
        category="Style", severity=INFO,
        message="Debug console statement left in code",
        suggestion="Remove or replace with a proper logger before shipping.",
        confidence="High",
        extensions=(".js", ".jsx", ".mjs", ".ts", ".tsx"),
        code_only=True,
    ),
    Rule(
        name="print-debug",
        pattern=r"^\s*print\s*\(",
        category="Style", severity=INFO,
        message="Debug print() statement left in code",
        suggestion="Remove or replace with the 'logging' module.",
        confidence="Low",
        extensions=(".py",), flags=re.MULTILINE,
        code_only=True,
    ),
    Rule(
        name="todo-marker",
        pattern=r"#\s*(TODO|FIXME|HACK|XXX)\b|//\s*(TODO|FIXME|HACK|XXX)\b",
        category="Maintenance", severity=INFO,
        message="Unresolved TODO/FIXME/HACK marker",
        suggestion="Resolve or file a tracked issue for this before merging.",
        confidence="High",
    ),
    Rule(
        name="loose-equality-js",
        pattern=r"[^=!<>]==[^=]|[^!=]!=[^=]",
        category="Logic", severity=INFO,
        message="Loose equality (==/!=) can trigger surprising type coercion",
        suggestion="Prefer strict equality (===/!==) unless coercion is explicitly intended.",
        confidence="Low",
        extensions=(".js", ".jsx", ".mjs", ".ts", ".tsx"),
        code_only=True,
    ),
]


def _snippet(lines, lineno, width=1):
    lo = max(0, lineno - 1 - width)
    hi = min(len(lines), lineno + width)
    return "\n".join(lines[lo:hi]).strip()


def run_regex_rules(path, text, ext):
    lines = text.splitlines()
    masked = None
    issues = []
    for rule in REGEX_RULES:
        if rule.extensions and ext not in rule.extensions:
            continue
        haystack = text
        if rule.code_only:
            if masked is None:
                masked = mask_code(text, ext)
            haystack = masked
        for m in rule.regex.finditer(haystack):
            lineno = text.count("\n", 0, m.start()) + 1
            issues.append(Issue(
                file=path, line=lineno, category=rule.category, severity=rule.severity,
                message=rule.message, suggestion=rule.suggestion, alternative=rule.alternative,
                confidence=rule.confidence, snippet=_snippet(lines, lineno),
            ))
    return issues


# ---- Python-specific AST checks (more precise than regex for this language) ----

class _PyVisitor(ast.NodeVisitor):
    def __init__(self, path, lines):
        self.path = path
        self.lines = lines
        self.issues = []
        self.imported_names = {}  # name -> lineno
        self.used_names = set()

    def _add(self, node, category, severity, message, suggestion, alternative="", confidence="High"):
        lineno = getattr(node, "lineno", 1)
        self.issues.append(Issue(
            file=self.path, line=lineno, category=category, severity=severity,
            message=message, suggestion=suggestion, alternative=alternative,
            confidence=confidence, snippet=_snippet(self.lines, lineno),
        ))

    def visit_Import(self, node):
        for alias in node.names:
            name = (alias.asname or alias.name).split(".")[0]
            self.imported_names[name] = node.lineno
        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        if node.module == "__future__":
            return  # compiler directives, never "used" by name
        if any(a.name == "*" for a in node.names):
            self._add(node, "Anti-pattern", WARNING,
                       f"Wildcard import from '{node.module}' pollutes the namespace and hides where names come from",
                       "Import only the specific names you need.", confidence="High")
        for alias in node.names:
            name = alias.asname or alias.name
            if name != "*":
                self.imported_names[name] = node.lineno
        self.generic_visit(node)

    def visit_Name(self, node):
        self.used_names.add(node.id)
        self.generic_visit(node)

    def visit_Assign(self, node):
        # Names listed in __all__ are re-exports, so count them as used.
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "__all__" and isinstance(node.value, (ast.List, ast.Tuple)):
                for elt in node.value.elts:
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                        self.used_names.add(elt.value)
        self.generic_visit(node)

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
            self._add(node, "Security", CRITICAL,
                      f"Use of {node.func.id}() can allow arbitrary code execution",
                      "Avoid eval/exec on any input that could be influenced by a user; use ast.literal_eval or explicit parsing instead.",
                      confidence="Medium")
        self.generic_visit(node)

    def visit_ExceptHandler(self, node):
        if node.type is None:
            self._add(node, "Logic", WARNING,
                       "Bare 'except:' swallows all exceptions, including KeyboardInterrupt/SystemExit",
                       "Catch a specific exception type instead.", confidence="High")
        elif isinstance(node.type, ast.Name) and node.type.id == "Exception":
            self._add(node, "Logic", INFO,
                       "Broad 'except Exception:' may hide unrelated bugs",
                       "Catch the narrowest exception type that can actually occur here.", confidence="Medium")
        self.generic_visit(node)

    def _check_mutable_defaults(self, node):
        for default in list(node.args.defaults) + list(node.args.kw_defaults):
            if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                self._add(node, "Logic", WARNING,
                          f"Mutable default argument in function '{node.name}' is shared across calls",
                          "Use 'None' as the default and create the list/dict/set inside the function body.",
                          alternative="def f(x=None):\n    if x is None:\n        x = []",
                          confidence="High")

    def visit_FunctionDef(self, node):
        self._check_mutable_defaults(node)
        body_lines = (node.end_lineno or node.lineno) - node.lineno
        if body_lines > 80:
            self._add(node, "Anti-pattern", WARNING,
                       f"Function '{node.name}' is {body_lines} lines long",
                       "Consider splitting into smaller, single-purpose functions.", confidence="Medium")
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node):
        self.visit_FunctionDef(node)

    def finalize(self):
        for name, lineno in self.imported_names.items():
            if name not in self.used_names and name != "*":
                self.issues.append(Issue(
                    file=self.path, line=lineno, category="Maintenance", severity=INFO,
                    message=f"Imported name '{name}' appears unused",
                    suggestion="Remove the unused import.", confidence="Medium",
                    snippet=_snippet(self.lines, lineno),
                ))
        return self.issues


def run_python_ast_rules(path, text):
    try:
        tree = ast.parse(text, filename=path)
    except SyntaxError as e:
        return [Issue(
            file=path, line=e.lineno or 1, category="Syntax", severity=CRITICAL,
            message=f"SyntaxError: {e.msg}",
            suggestion="Fix the syntax error before further analysis can run on this file.",
            confidence="High", snippet=_snippet(text.splitlines(), e.lineno or 1),
        )]
    visitor = _PyVisitor(path, text.splitlines())
    visitor.visit(tree)
    return visitor.finalize()


def analyze_file(path, text, ext):
    issues = run_regex_rules(path, text, ext)
    if ext == ".py":
        issues.extend(run_python_ast_rules(path, text))
    return issues
