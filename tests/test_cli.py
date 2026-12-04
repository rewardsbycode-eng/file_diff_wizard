import json
import os
import subprocess
import sys

import pytest

import file_diff_wizard as cli

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(*args):
    return subprocess.run([sys.executable, os.path.join(ROOT, "file_diff_wizard.py"), *args],
                          capture_output=True, text=True)


def test_clean_file_exits_zero(tmp_path):
    f = tmp_path / "ok.py"
    f.write_text("def f():\n    return 1\n")
    assert cli.main([str(f)]) == 0


def test_critical_issue_exits_two(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("eval(input())\n")
    assert cli.main([str(f)]) == 2


def test_bad_flag_exits_one_not_two():
    with pytest.raises(SystemExit) as e:
        cli.main(["--no-such-flag", "x.py"])
    assert e.value.code == 1


def test_staged_without_git_is_an_error(tmp_path):
    f = tmp_path / "ok.py"
    f.write_text("x = 1\n")
    with pytest.raises(SystemExit) as e:
        cli.main([str(f), "--staged"])
    assert e.value.code == 1


def test_missing_path_explains_why():
    r = run("definitely_missing.py")
    assert r.returncode == 1
    assert "Path not found" in r.stderr


def test_json_and_html_output(tmp_path):
    f = tmp_path / "a.py"
    f.write_text("import os\n")
    out = tmp_path / "r.json"
    assert cli.main([str(f), "--format", "json", "--output", str(out)]) == 0
    data = json.loads(out.read_text())
    assert data["bugs_found"] == 1
    html = tmp_path / "r.html"
    cli.main([str(f), "--format", "html", "--output", str(html)])
    assert "<table>" in html.read_text()


def test_entry_script_is_executable():
    assert os.access(os.path.join(ROOT, "file_diff_wizard.py"), os.X_OK)
