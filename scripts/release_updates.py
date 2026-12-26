"""Make a release when an update of Dependabot changed what the package asks pip to install.

It compares main with the last release, so it can run at any time: when there is nothing to release, it only says why.
The new version number is in a commit on top of main. The workflow pushes it there after the release.
"""

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

PACKAGE = "dspace"
AUTHOR = ("-c", "user.name=github-actions[bot]", "-c", "user.email=github-actions[bot]@users.noreply.github.com")


def run(*command: str) -> str:
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, encoding="utf-8").stdout


def requirements(pyproject: str) -> dict[str, str]:
    """What pip reads from the package: the version of each dependency, with the ones of the extras."""
    dependencies = tomllib.loads(pyproject)["tool"]["poetry"]["dependencies"]
    return {name: value if isinstance(value, str) else value["version"] for name, value in dependencies.items()}


def version_of(pyproject: str) -> str:
    return tomllib.loads(pyproject)["tool"]["poetry"]["version"]


def number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def next_version(version: str) -> str:
    major, minor, patch = number(version)
    return f"{major}.{minor}.{patch + 1}"


def last_release() -> str:
    versions = [tag[1:] for tag in run("git", "tag").split() if re.fullmatch(r"v\d+\.\d+\.\d+", tag)]
    return max(versions, key=number)


def planned_version(last: str) -> tuple[str, int] | None:
    """A version after the last one in an open pull request of this repository. Those of forks could have anything."""
    for pull in json.loads(run("gh", "pr", "list", "--limit", "100", "--json", "number,isCrossRepository")):
        if not pull["isCrossRepository"]:
            run("git", "fetch", "--quiet", "origin", f"refs/pull/{pull['number']}/head")
            version = version_of(run("git", "show", "FETCH_HEAD:pyproject.toml"))
            if number(version) > number(last):
                return version, pull["number"]
    return None


def reason_to_wait(last: str, released: str, current: str) -> str | None:
    if requirements(released) == requirements(current):
        return f"The package asks for the same as {last}, so nothing changes for who installs it."
    if number(version_of(current)) > number(last):
        return f"Version {version_of(current)} is in main and was not released yet. This goes out with it."
    if run("git", "diff", "--name-only", f"v{last}", "HEAD", "--", PACKAGE):
        return f"The code in main changed after {last}. This goes out with the next version."
    if planned := planned_version(last):
        return f"The pull request #{planned[1]} has version {planned[0]}. This goes out with it."
    return None


def notes(released: str, current: str) -> str:
    before, after = requirements(released), requirements(current)
    lines = ["This version only changes which versions of other packages it works with:", ""]
    for name in sorted(before | after):
        if name not in after:
            lines.append(f"- `{name}` is not needed any more.")
        elif name not in before:
            lines.append(f"- `{name}`: `{after[name]}`. It is new.")
        elif before[name] != after[name]:
            lines.append(f"- `{name}`: `{after[name]}`. Before, it was `{before[name]}`.")
    return "\n".join(lines)


def publish_release(version: str, text: str) -> None:
    pyproject = Path("pyproject.toml")
    content, changes = re.subn(
        r'^version = ".*"$',
        f'version = "{version}"',
        pyproject.read_text(encoding="utf-8"),
        count=1,
        flags=re.MULTILINE,
    )
    assert changes and version_of(content) == version
    pyproject.write_text(content, encoding="utf-8")
    tag = f"v{version}"
    run("git", *AUTHOR, "commit", "--quiet", "--message", f"Release {version}", "pyproject.toml")
    run("git", "tag", tag)
    run("git", "push", "--quiet", "origin", f"refs/tags/{tag}")
    try:
        run("gh", "release", "create", tag, "--verify-tag", "--title", version, "--notes", text)
    except subprocess.CalledProcessError:
        # Without its release, the tag would make the next run think that this version is out
        run("git", "push", "--quiet", "--delete", "origin", f"refs/tags/{tag}")
        raise


def main() -> int:
    last = last_release()
    released = run("git", "show", f"v{last}:pyproject.toml")
    current = run("git", "show", "HEAD:pyproject.toml")
    if reason := reason_to_wait(last, released, current):
        print(f"::notice::No release. {reason}")
        return 0
    version = next_version(last)
    publish_release(version, notes(released, current))
    print(f"::notice::Released {version}.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"tag=v{version}", file=output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
