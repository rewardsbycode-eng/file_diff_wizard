import textwrap

from wizard import bug_rules


def issues_for(source, ext=".py", path="sample"):
    return bug_rules.analyze_file(path + ext, textwrap.dedent(source), ext)


def messages(issues):
    return [i.message for i in issues]


def test_bare_except_reported_once():
    found = issues_for("""
        try:
            pass
        except:
            pass
    """)
    assert sum("Bare 'except:'" in m for m in messages(found)) == 1


def test_eval_in_comment_or_string_is_ignored():
    found = issues_for("""
        # eval(x) in a comment
        msg = "never call eval() here"
    """)
    assert not any("eval" in m for m in messages(found))


def test_real_eval_and_exec_calls_are_flagged():
    found = issues_for("""
        eval("1")
        exec("x = 1")
    """)
    sec = [i for i in found if i.category == "Security"]
    assert [i.line for i in sec] == [2, 3]


def test_literal_eval_is_not_flagged():
    found = issues_for("""
        import ast
        ast.literal_eval("[1]")
    """)
    assert not any(i.category == "Security" for i in found)


def test_js_regex_exec_is_not_eval():
    found = issues_for("const m = re.exec(s);\nconst r = child.exec('ls');\n", ext=".js")
    assert not any(i.category == "Security" for i in found)


def test_js_eval_and_new_function_flagged():
    found = issues_for("eval(code);\nconst f = new Function('a', body);\n", ext=".js")
    assert [i.line for i in found if i.category == "Security"] == [1, 2]


def test_js_console_log_in_comment_ignored():
    found = issues_for("// console.log(x)\nconst s = 'console.log(y)';\nconsole.log(z);\n", ext=".js")
    assert [i.line for i in found if "console" in i.message] == [3]


def test_js_strict_equality_not_flagged_as_loose():
    found = issues_for("if (a === b && c !== d) {}\n", ext=".js")
    assert not any("Loose equality" in m for m in messages(found))
    found = issues_for("if (a == b) {}\n", ext=".js")
    assert any("Loose equality" in m for m in messages(found))


def test_secret_with_prefixed_name_is_caught():
    secret = "s3cr3t" + "Value99"
    for line in (f'DB_PASSWORD = "{secret}"', f'client_secret = "{secret}"', f'"apiKey": "{secret}"'):
        found = issues_for(line + "\n")
        assert any("hardcoded credential" in m for m in messages(found)), line


def test_password_comparison_is_not_a_secret():
    found = issues_for('if password == "abcdefghij":\n    pass\n')
    assert not any("hardcoded credential" in m for m in messages(found))


def test_future_import_not_reported_unused():
    found = issues_for("from __future__ import annotations\n")
    assert not any("unused" in m for m in messages(found))


def test_names_in_dunder_all_count_as_used():
    found = issues_for("""
        from .x import thing
        __all__ = ["thing"]
    """)
    assert not any("unused" in m for m in messages(found))


def test_unused_import_still_reported():
    found = issues_for("import os\n")
    assert any("'os' appears unused" in m for m in messages(found))


def test_mutable_default_advice_preserves_empty_list():
    found = issues_for("def f(x=[]):\n    return x\n")
    advice = next(i.alternative for i in found if "Mutable default" in i.message)
    assert "is None" in advice
    assert "x or []" not in advice


def test_syntax_error_reported():
    found = issues_for("def broken(:\n")
    assert any(i.category == "Syntax" for i in found)


def test_tool_does_not_flag_its_own_source_as_critical():
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paths = [os.path.join(root, "file_diff_wizard.py")]
    pkg = os.path.join(root, "wizard")
    paths += [os.path.join(pkg, f) for f in os.listdir(pkg) if f.endswith(".py")]
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            critical = [i for i in bug_rules.analyze_file(path, fh.read(), ".py") if i.severity == "Critical"]
        assert critical == [], path
