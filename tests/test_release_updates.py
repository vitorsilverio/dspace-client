"""The release after an update of Dependabot, on a real git repository, with a simulated gh."""

import json
import re
import subprocess

import pytest
import release_updates

PYPROJECT = """
[tool.poetry]
name = "dspace-client"
version = "1.0.1"

[tool.poetry.dependencies]
python = "^3.11"
httpx = ">=0.24.1,<1.0"
playwright = { version = "^1.50", optional = true }

[tool.poetry.group.dev.dependencies]
ruff = "==0.17.8"
"""


class Repository:
    def __init__(self, folder):
        self.folder = folder
        self.pulls = []
        self.releases = {}
        self.refuses = False
        self.git("init", "--quiet", "--bare", "--initial-branch=main", str(folder / "origin"))
        self.git("clone", "--quiet", str(folder / "origin"), str(folder / "work"))
        self.git("checkout", "--quiet", "-B", "main")
        self.write("pyproject.toml", PYPROJECT)
        (folder / "work" / release_updates.PACKAGE).mkdir(parents=True)
        self.write(f"{release_updates.PACKAGE}/code.py", "")
        self.commit()
        for tag in ("v0.9.0", "v1.0.1", "v1.0.0", "docs"):
            self.git("tag", tag)
        self.git("push", "--quiet", "--tags", "origin", "main")

    def git(self, *command):
        work = self.folder / "work"
        where = ("-C", str(work)) if work.exists() else ()
        return subprocess.run(
            ("git", *where, *release_updates.AUTHOR, *command), check=True, capture_output=True, encoding="utf-8"
        ).stdout.strip()

    def write(self, name, content):
        (self.folder / "work" / name).write_text(content, encoding="utf-8")

    def replace(self, old, new):
        text = (self.folder / "work" / "pyproject.toml").read_text(encoding="utf-8")
        assert old in text
        self.write("pyproject.toml", text.replace(old, new))

    def commit(self):
        self.git("add", ".")
        self.git("commit", "--quiet", "--message", "Change")

    def pull(self, version, fork=False):
        """Open a pull request that sets the version, and go back to main."""
        self.git("checkout", "--quiet", "-b", "planned")
        self.replace('version = "1.0.1"', f'version = "{version}"')
        self.commit()
        self.git("push", "--quiet", "origin", "planned:refs/pull/50/head")
        self.git("checkout", "--quiet", "main")
        self.pulls = [{"number": 50, "isCrossRepository": fork}]

    def gh(self, *command):
        if command[:2] == ("pr", "list"):
            return json.dumps(self.pulls)
        assert command[:2] == ("release", "create")
        if self.refuses:
            raise subprocess.CalledProcessError(1, "gh")
        self.releases[command[2]] = command[command.index("--notes") + 1]
        return ""

    def tags(self):
        return self.git("ls-remote", "--tags", "origin")


@pytest.fixture
def repository(tmp_path, monkeypatch):
    repository = Repository(tmp_path)
    monkeypatch.chdir(tmp_path / "work")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    real = release_updates.run
    monkeypatch.setattr(release_updates, "run", lambda *c: repository.gh(*c[1:]) if c[0] == "gh" else real(*c))
    return repository


def test_releases_the_next_version(repository, tmp_path):
    repository.replace("<1.0", "<2.0")
    repository.commit()
    main = repository.git("rev-parse", "main")
    release_updates.main()
    assert repository.releases == {
        "v1.0.2": "This version only changes which versions of other packages it works with:\n\n"
        "- `httpx`: `>=0.24.1,<2.0`. Before, it was `>=0.24.1,<1.0`."
    }
    assert (tmp_path / "output").read_text() == "tag=v1.0.2\n"
    # The tag has one commit more than main, with only the number, and the workflow can push it to main
    assert "refs/tags/v1.0.2" in repository.tags()
    assert repository.git("rev-parse", "v1.0.2~1") == main
    assert repository.git("diff", "--unified=0", main, "v1.0.2").splitlines()[-2:] == [
        '-version = "1.0.1"',
        '+version = "1.0.2"',
    ]
    repository.git("push", "--quiet", "origin", "HEAD:main")
    release_updates.main()
    assert list(repository.releases) == ["v1.0.2"]


def test_the_optional_dependencies_count_too(repository):
    repository.replace("^1.50", ">=1.50,<3.0")
    repository.commit()
    release_updates.main()
    assert "playwright" in repository.releases["v1.0.2"]


def test_works_when_the_number_did_not_get_to_main(repository):
    repository.replace("<1.0", "<2.0")
    repository.commit()
    release_updates.main()
    repository.git("reset", "--quiet", "--hard", "HEAD~1")
    release_updates.main()
    assert list(repository.releases) == ["v1.0.2"]
    repository.replace("^1.50", ">=1.50,<3.0")
    repository.commit()
    release_updates.main()
    assert list(repository.releases) == ["v1.0.2", "v1.0.3"]


def test_a_second_update_gets_another_version(repository):
    repository.replace("<1.0", "<2.0")
    repository.commit()
    release_updates.main()
    repository.replace("^1.50", ">=1.50,<3.0")
    repository.commit()
    release_updates.main()
    assert list(repository.releases) == ["v1.0.2", "v1.0.3"]
    assert "httpx" not in repository.releases["v1.0.3"]


def test_no_release_when_the_package_asks_for_the_same(repository, tmp_path, capsys):
    repository.replace("0.17.8", "0.18.0")
    repository.write("poetry.lock", "newer")
    repository.commit()
    release_updates.main()
    assert not repository.releases
    assert not (tmp_path / "output").exists()
    assert "nothing changes for who installs it" in capsys.readouterr().out


def test_waits_for_a_version_that_is_in_main(repository, capsys):
    repository.replace("<1.0", "<2.0")
    repository.replace('version = "1.0.1"', 'version = "1.1.0"')
    repository.commit()
    release_updates.main()
    assert not repository.releases
    assert "Version 1.1.0 is in main and was not released yet" in capsys.readouterr().out


def test_does_not_release_code_that_waits_for_a_version(repository, capsys):
    repository.replace("<1.0", "<2.0")
    repository.write(f"{release_updates.PACKAGE}/code.py", "half = True")
    repository.commit()
    release_updates.main()
    assert not repository.releases
    assert "The code in main changed after 1.0.1" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("version", "fork", "releases"),
    [("1.0.2", False, 0), ("1.1.0", False, 0), ("2.0.0rc1", False, 0), ("1.0.0", False, 1), ("1.1.0", True, 1)],
)
def test_goes_out_with_the_version_of_an_open_pull_request(repository, version, fork, releases):
    repository.pull(version, fork)
    repository.replace("<1.0", "<2.0")
    repository.commit()
    release_updates.main()
    assert len(repository.releases) == releases


def test_can_run_again_when_the_release_fails(repository):
    repository.replace("<1.0", "<2.0")
    repository.commit()
    repository.refuses = True
    with pytest.raises(subprocess.CalledProcessError):
        release_updates.main()
    assert "v1.0.2" not in repository.tags()


def test_says_what_was_added_and_removed():
    text = release_updates.notes(PYPROJECT, PYPROJECT.replace('httpx = ">=0.24.1,<1.0"', 'httpcore = "^1.0"'))
    assert "- `httpx` is not needed any more." in text
    assert "- `httpcore`: `^1.0`. It is new." in text


def test_reads_the_project(monkeypatch):
    with open("pyproject.toml", encoding="utf-8") as file:
        text = file.read()
    assert {"httpx", "pydantic", "pyjwt", "playwright"} <= set(release_updates.requirements(text))
    assert release_updates.number(release_updates.version_of(text)) >= (1, 0, 1)


def test_github_accepts_how_dependabot_changes_versions():
    with open(".github/dependabot.yml", encoding="utf-8") as file:
        strategies = re.findall(r"^ +versioning-strategy: (\S+)$", file.read(), re.MULTILINE)
    # With "widen", which exists for other languages, GitHub refuses the file and there are no updates
    assert strategies == ["auto"]
