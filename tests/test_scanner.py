import os

from wizard import scanner


def make(tmp_path, *names):
    out = []
    for n in names:
        p = tmp_path / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x = 1\n")
        out.append(str(p))
    return out


def test_explicit_file_cap_applies(tmp_path):
    files = make(tmp_path, *[f"f{i}.py" for i in range(5)])
    got, warnings = scanner.resolve_targets(files)
    assert len(got) == 4
    assert any("--force" in w for w in warnings)


def test_force_lifts_cap(tmp_path):
    files = make(tmp_path, *[f"f{i}.py" for i in range(5)])
    got, warnings = scanner.resolve_targets(files, force=True)
    assert len(got) == 5 and warnings == []


def test_duplicates_do_not_count_toward_cap(tmp_path):
    f = make(tmp_path, "a.py")[0]
    got, warnings = scanner.resolve_targets([f] * 5)
    assert got == [f] and warnings == []


def test_skip_dirs_including_egg_info(tmp_path):
    make(tmp_path, "src/a.py", "node_modules/b.js", "pkg.egg-info/c.py", ".github/d.py")
    got, _ = scanner.resolve_targets([str(tmp_path)])
    assert [os.path.basename(f) for f in got] == ["a.py"]


def test_cap_warning_only_when_truncated(tmp_path):
    make(tmp_path, "a.py", "b.py")
    _, warnings = scanner.resolve_targets([str(tmp_path)], max_files=2)
    assert warnings == []
    make(tmp_path, "c.py")
    got, warnings = scanner.resolve_targets([str(tmp_path)], max_files=2)
    assert len(got) == 2 and any("capped" in w for w in warnings)


def test_missing_path_warns(tmp_path):
    got, warnings = scanner.resolve_targets([str(tmp_path / "nope.py")])
    assert got == [] and any("not found" in w for w in warnings)
