import subprocess

import pytest
from check_contract import describe_changes


@pytest.fixture
def contract(tmp_path):
    """A clone of a small contract repository, and a function that commits files to the original."""
    origin = tmp_path / "origin"
    clone = tmp_path / "clone"

    def git(folder, *args):
        identity = ["-c", "user.name=Test", "-c", "user.email=test@example.org"]
        command = ["git", "-C", str(folder), *identity, *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    def commit(branch, **files):
        git(origin, "checkout", "-q", "-B", branch)
        for name, text in files.items():
            path = origin / name.replace("__", "/")
            path = path.with_suffix(".md")
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
        git(origin, "add", ".")
        git(origin, "commit", "-q", "-m", "Change")
        if clone.exists():
            git(clone, "fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*")
        return git(origin, "rev-parse", "HEAD")

    origin.mkdir()
    git(origin, "init", "-q")
    commit("dspace-9_x", items="old\n")
    first = commit("dspace-10_x", items="one\n")
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    return str(clone), first, commit


def test_nothing_new(contract):
    clone, first, _ = contract
    assert describe_changes(clone, "dspace-10_x", first) == ""


def test_lists_the_changed_files(contract):
    clone, first, commit = contract
    latest = commit("dspace-10_x", items="one\ntwo\n", versions="new\n")
    text = describe_changes(clone, "dspace-10_x", first)
    assert f"compare/{first}...{latest}" in text
    assert f"/blob/{latest}/items.md) | 1 | 0 |" in text
    assert f"/blob/{latest}/versions.md) | 1 | 0 |" in text
    # The workflow reads the commit from the line before the last
    assert text.splitlines()[-2] == f"dspace-10_x {latest}"


def test_ignores_files_that_are_not_the_contract(contract):
    clone, first, commit = contract
    commit("dspace-10_x", **{".github__pull_request_template": "x\n"})
    assert describe_changes(clone, "dspace-10_x", first) == ""


def test_new_dspace_version(contract):
    clone, first, commit = contract
    latest = commit("dspace-11_x", items="one\ntwo\n")
    text = describe_changes(clone, "dspace-10_x", first)
    assert "`dspace-11_x`" in text
    assert text.splitlines()[-2] == f"dspace-11_x {latest}"
