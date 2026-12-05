import json
import os
import shutil
import subprocess

import pytest

import file_diff_wizard as cli
from wizard import diff_analyzer
from wizard.diff_analyzer import parse_unified

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def test_parse_unified_tracks_new_line_numbers():
    unified = ("--- a\n+++ b\n@@ -1,3 +1,4 @@\n a\n-b\n+B\n+C\n c\n"
               "@@ -10 +11,2 @@\n x\n+y\n")
    assert parse_unified(unified) == (3, 1, {2, 3, 12})


def test_removed_line_that_starts_with_dashes_is_counted():
    unified = "--- a\n+++ b\n@@ -1,2 +1 @@\n--- not a header\n keep\n"
    assert parse_unified(unified) == (0, 1, set())


def test_file_diff_marks_changed_lines(tmp_path):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_text("x = 1\ny = 2\n")
    b.write_text("x = 1\ny = 3\nz = 4")  # no trailing newline
    fd = diff_analyzer.diff_files(str(a), str(b)).file_diffs[0]
    assert (fd.added, fd.removed, fd.changed_lines) == (2, 1, {2, 3})
    assert "-y = 2" in fd.unified and "+z = 4" in fd.unified


def test_identical_files_have_no_diff(tmp_path):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_text("x = 1\n")
    b.write_text("x = 1\n")
    assert diff_analyzer.diff_files(str(a), str(b)).file_diffs == []


def test_dir_diff_statuses_and_binary(tmp_path):
    for d in ("v1", "v2"):
        (tmp_path / d).mkdir()
    (tmp_path / "v1/same.py").write_text("a = 1\n")
    (tmp_path / "v2/same.py").write_text("a = 1\n")
    (tmp_path / "v1/old.py").write_text("a = 1\n")
    (tmp_path / "v2/new.py").write_text("a = 1\n")
    (tmp_path / "v1/img.bin").write_bytes(b"\0\1")
    (tmp_path / "v2/img.bin").write_bytes(b"\0\2")
    res = diff_analyzer.diff_directories(str(tmp_path / "v1"), str(tmp_path / "v2"))
    got = {fd.path_after if fd.status != "removed" else fd.path_before: fd.status for fd in res.file_diffs}
    assert got == {"img.bin": "binary", "new.py": "added", "old.py": "removed"}


def test_diff_mode_only_reports_changed_lines(tmp_path, capsys):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_text("try:\n    pass\nexcept:\n    pass\n")
    b.write_text("try:\n    pass\nexcept:\n    pass\nimport os\n")
    out = tmp_path / "r.json"
    cli.main([str(a), str(b), "--diff", "--format", "json", "--output", str(out)])
    data = json.loads(out.read_text())
    assert [i["line"] for i in data["issues"]] == [5]  # the unused import, not the old bare except
    assert data["diff"]["issues_on_unchanged_lines"] == 1
    assert data["diff"]["files"][0]["changed_lines"] == [5]
    cli.main([str(a), str(b), "--diff", "--all-lines", "--format", "json", "--output", str(out)])
    assert len(json.loads(out.read_text())["issues"]) == 2


def test_diff_mode_rejects_missing_or_mixed_paths(tmp_path):
    f = tmp_path / "a.py"
    f.write_text("x = 1\n")
    for args in ([str(f), str(tmp_path / "nope.py"), "--diff"], [str(f), str(tmp_path), "--diff"]):
        with pytest.raises(SystemExit) as e:
            cli.main(args)
        assert e.value.code == 1


def test_diff_only_flags_require_diff_mode(tmp_path):
    f = tmp_path / "a.py"
    f.write_text("x = 1\n")
    for flag in ("--all-lines", "--show-diff", "--no-untracked"):
        with pytest.raises(SystemExit) as e:
            cli.main([str(f), flag])
        assert e.value.code == 1


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    git(tmp_path, "config", "commit.gpgsign", "false")
    (tmp_path / "sub").mkdir()
    (tmp_path / "legacy.py").write_text("try:\n    pass\nexcept:\n    pass\n")
    (tmp_path / "sub/s.py").write_text("x = 1\n")
    (tmp_path / "gone.py").write_text("a = 1\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "init")
    return tmp_path


@needs_git
def test_git_includes_untracked_and_deleted(repo):
    (repo / "new.py").write_text("k = eval('1')\n")
    (repo / "gone.py").unlink()
    (repo / "sub/s.py").write_text("x = 2\n")
    res = diff_analyzer.diff_git(str(repo))
    got = {fd.path_after: fd.status for fd in res.file_diffs}
    assert got == {"new.py": "added", "gone.py": "removed", "sub/s.py": "modified"}
    res = diff_analyzer.diff_git(str(repo), include_untracked=False)
    assert "new.py" not in {fd.path_after for fd in res.file_diffs}


@needs_git
def test_git_scoped_to_subfolder(repo):
    (repo / "sub/s.py").write_text("x = 2\n")
    (repo / "legacy.py").write_text("y = 1\n")
    res = diff_analyzer.diff_git(str(repo / "sub"))
    assert [fd.path_after for fd in res.file_diffs] == ["s.py"]
    assert res.file_diffs[0].after_path_on_disk == os.path.join(str(repo / "sub"), "s.py")


@needs_git
def test_git_staged_only(repo):
    (repo / "sub/s.py").write_text("x = 2\n")
    (repo / "legacy.py").write_text("y = 1\n")
    git(repo, "add", "legacy.py")
    res = diff_analyzer.diff_git(str(repo), staged=True)
    assert [fd.path_after for fd in res.file_diffs] == ["legacy.py"]


@needs_git
def test_git_mode_ignores_issues_in_untouched_files(repo):
    # legacy.py has a bare except but isn't changed, so it must not be reported or scanned.
    (repo / "sub/s.py").write_text("x = 2\n")
    assert cli.main([str(repo), "--git"]) == 0
    (repo / "new.py").write_text("eval(input())\n")
    assert cli.main([str(repo), "--git"]) == 2


@needs_git
def test_git_no_changes_is_not_an_error(repo, capsys):
    assert cli.main([str(repo), "--git"]) == 0
    assert "No changes found" in capsys.readouterr().out


@needs_git
def test_git_outside_repo_is_an_error(tmp_path):
    assert cli.main([str(tmp_path), "--git"]) == 1


@needs_git
def test_html_report_shows_diff(repo, tmp_path):
    (repo / "sub/s.py").write_text("x = 2\n")
    out = tmp_path / "r.html"
    cli.main([str(repo), "--git", "--format", "html", "--output", str(out)])
    html = out.read_text()
    assert "Changed files" in html and 'class="add">+x = 2' in html
