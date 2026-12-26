"""Describe what changed in the DSpace REST Contract since the commit this library was checked against.

Usage: check_contract.py CLONE

CLONE is a clone of https://github.com/DSpace/RestContract with its history. The commit is in
.github/rest-contract. Prints the text for an issue, or nothing when there is nothing new.
"""

import re
import subprocess
import sys
from pathlib import Path

PIN = Path(__file__).parent.parent / ".github" / "rest-contract"
URL = "https://github.com/DSpace/RestContract"


def git(clone: str, *args: str) -> str:
    return subprocess.run(["git", "-C", clone, *args], check=True, capture_output=True, text=True).stdout


def newest_release_branch(clone: str) -> tuple[str, str]:
    """The branch of the highest DSpace version, such as dspace-10_x, and its commit."""
    refs = git(clone, "for-each-ref", "--format=%(refname:lstrip=3) %(objectname)", "refs/remotes/origin")
    branches = [ref.split() for ref in refs.splitlines()]
    versions = [(int(m[1]), name, commit) for name, commit in branches if (m := re.fullmatch(r"dspace-(\d+)_x", name))]
    _, name, commit = max(versions)
    return name, commit


def describe_changes(clone: str, pinned_branch: str, pinned_commit: str) -> str:
    branch, commit = newest_release_branch(clone)
    # The contract itself is the Markdown files in the top folder
    diff = git(clone, "diff", "--numstat", "--no-renames", pinned_commit, commit, "--", ":(glob)*.md")
    files = [line.split("\t") for line in diff.splitlines()]
    if not files and branch == pinned_branch:
        return ""

    lines = []
    if branch != pinned_branch:
        lines += [
            f"There is a contract for a new DSpace version: `{branch}` (this library follows `{pinned_branch}`).",
            "",
        ]
    lines += [f"[Everything that changed]({URL}/compare/{pinned_commit}...{commit})", ""]
    if files:
        lines += ["| File | Added lines | Removed lines |", "| --- | --- | --- |"]
        lines += [f"| [{name}]({URL}/blob/{commit}/{name}) | {added} | {removed} |" for added, removed, name in files]
        lines.append("")
    lines += [
        "Once the library covers the changes, or when they don't affect it, put this line in `.github/rest-contract`:",
        "```",
        f"{branch} {commit}",
        "```",
    ]
    return "\n".join(lines)


def main():
    clone = sys.argv[1]
    pinned_branch, pinned_commit = PIN.read_text().split()
    text = describe_changes(clone, pinned_branch, pinned_commit)
    if text:
        print(text)


if __name__ == "__main__":
    main()
