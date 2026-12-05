import textwrap

from wizard.summarizer import summarize_file


def test_js_control_flow_is_not_counted_as_functions():
    src = textwrap.dedent("""
        function a() {
          if (x) {
            for (let i = 0; i < 3; i++) {
              while (y) { z(); }
            }
          }
          if (a && b || c) {}
        }
        const b = () => { return 1; };
        class K { method(arg) { return arg; } }
    """)
    fs = summarize_file("x.js", src, "JavaScript")
    assert fs.functions == 3  # a, the arrow function, method
    assert fs.classes == 1
    assert fs.complexity == 6  # if, for, while, if, &&, ||


def test_python_counts_async_def_and_uses_ast():
    src = textwrap.dedent("""
        class A:
            def m(self):
                # if this were counted as a branch it would be wrong
                return 1 if self and other else 2

        async def g():
            for x in y:
                pass
    """)
    fs = summarize_file("x.py", src, "Python")
    assert fs.functions == 2
    assert fs.classes == 1
    assert fs.complexity == 3  # ternary, "and", for


def test_line_counts():
    fs = summarize_file("x.py", "# c\n\nx = 1\n", "Python")
    assert (fs.total_lines, fs.comment_lines, fs.blank_lines, fs.code_lines) == (3, 1, 1, 1)
