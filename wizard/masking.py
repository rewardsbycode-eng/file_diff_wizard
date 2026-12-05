"""Blank out comments and string literals so code-only rules don't fire inside them.

Masked text keeps the exact same length and newline positions as the original,
so match offsets and line numbers computed on it still point at the real source.
"""

import io
import tokenize

C_LIKE = {".js", ".jsx", ".mjs", ".ts", ".tsx", ".java", ".go", ".c", ".h", ".cpp",
          ".hpp", ".cs", ".rs", ".php"}
HASH_COMMENT = {".rb", ".sh", ".bash"}


def _blank(chars, start, end):
    for k in range(start, end):
        if chars[k] != "\n":
            chars[k] = " "


def _line_offsets(text):
    offsets = [0]
    for line in text.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def _mask_python(text):
    chars = list(text)
    offsets = _line_offsets(text)
    string_types = {tokenize.STRING}
    for name in ("FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END",
                 "TSTRING_START", "TSTRING_MIDDLE", "TSTRING_END"):
        if hasattr(tokenize, name):
            string_types.add(getattr(tokenize, name))
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT or tok.type in string_types:
                start = offsets[tok.start[0] - 1] + tok.start[1]
                end = offsets[tok.end[0] - 1] + tok.end[1]
                _blank(chars, start, end)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return text  # unparseable: fall back to the raw text rather than hide code
    return "".join(chars)


def _mask_scan(text, line_comment, block_comments, quotes):
    """Single-pass scanner for languages with simple comment/string syntax."""
    chars = list(text)
    i, n = 0, len(text)
    while i < n:
        if line_comment and text.startswith(line_comment, i):
            j = text.find("\n", i)
            j = n if j == -1 else j
            _blank(chars, i, j)
            i = j
        elif block_comments and text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j == -1 else j + 2
            _blank(chars, i, j)
            i = j
        elif text[i] in quotes:
            q = text[i]
            j = i + 1
            while j < n and text[j] != q:
                if text[j] == "\\":
                    j += 1
                elif text[j] == "\n" and q != "`":
                    break  # unterminated single-line string: stop at end of line
                j += 1
            j = min(j + 1, n)
            _blank(chars, i + 1, j - 1)  # keep the quote characters themselves
            i = j
        else:
            i += 1
    return "".join(chars)


def mask_code(text, ext):
    """Return text with comments and string contents replaced by spaces."""
    if ext == ".py":
        return _mask_python(text)
    if ext in C_LIKE:
        quotes = "'\"`" if ext in {".js", ".jsx", ".mjs", ".ts", ".tsx", ".go"} else "'\""
        if ext == ".rs":
            quotes = '"'  # ' is also a lifetime marker in Rust
        return _mask_scan(text, "//", True, quotes)
    if ext in HASH_COMMENT:
        return _mask_scan(text, "#", False, "'\"")
    return text
