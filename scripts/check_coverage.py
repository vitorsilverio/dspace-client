"""Say which operations of the DSpace REST Contract were not called by the tests.

Usage: check_coverage.py CLONE REQUESTS...

CLONE is a clone of https://github.com/DSpace/RestContract. The files with the requests are written by
``pytest --requests FILE``, best in the tests against a real server. .github/contract-coverage.toml has the operations
that are known to be missing, and why. Prints a report, and fails when that file doesn't say the same as the tests.
"""

import re
import subprocess
import sys
import tomllib
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

FOLDER = Path(__file__).parent.parent / ".github"
URL = "https://github.com/DSpace/RestContract"
VERBS = "GET|POST|PUT|PATCH|DELETE|HEAD"
ADDRESS = r"(?:/server)?/*((?:api|signposting|ldn)(?:/[^\s*`'\"]*)?)"
# These explain things that many endpoints have in common, with addresses only as examples
GENERAL_PAGES = {"README", "endpoints", "patch", "metadata-patch", "projections", "search-rels", "submission"}
# What stands for an id, in the different ways that the contract writes it
UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
PLACEHOLDER = rf"\$?\{{[^}}/]*\}}|<[^>]*>|\[uuid\]|{UUID}|(?<=/):[\w-]+|(?<=/)\d+(?=/|$)"

ALONE = re.compile(rf"\W*(?:({VERBS}) +)?/?{ADDRESS}(?=\W*$|\*\*|```|\?)")
UNSUPPORTED = re.compile(r"^[\W_]*(Unsupported|Not allowed)|(?i:not implemented)|(is not|no longer) supported")


def operation(verb: str, address: str) -> str:
    # The parameters are optional parts of the same operation
    path = re.sub(PLACEHOLDER, "{}", address).split("?")[0].split("[")[0]
    return f"{verb} /{re.sub('/+', '/', path).strip('/.')}"


def read_operations(text: str) -> set[str]:
    """The operations in a page of the contract, without the ones that it says that don't exist."""
    # Some commands go on in the next line
    text = re.sub(r"\\\n\s*", " ", text)
    found = set()
    unsupported = set()
    lines = text.splitlines()
    for number, line in enumerate(lines):
        # An address by itself, as in **GET /api/core/items/<:uuid>**. Without a verb it is something to read
        if not line.startswith("* ") and (match := ALONE.match(line)):
            found.add(operation(match[1] or "GET", match[2]))
            following = next((text for text in lines[number + 1 :] if text.strip()), "")
            if UNSUPPORTED.search(following):
                unsupported.add(operation(match[1] or "GET", match[2]))
        # An example with curl, as in curl -X POST "https://demo.dspace.org/server/api/core/items"
        if (verb := re.search(rf"-X +({VERBS})\b", line)) and (match := re.search(rf"[}}\w]{ADDRESS}", line)):
            found.add(operation(verb[1], match[1]))
    return found - unsupported


def read_contract(clone: str, commit: str) -> dict[str, set[str]]:
    """The operations of the contract, with the pages that they are in."""

    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", clone, *args], check=True, capture_output=True, text=True).stdout

    pages = defaultdict(set)
    for name in git("ls-tree", "--name-only", commit).splitlines():
        if name.endswith(".md") and name.removesuffix(".md") not in GENERAL_PAGES:
            for found in read_operations(git("show", f"{commit}:{name}")):
                pages[found].add(name)
    return pages


def called(requests: list[str], operations: set[str]) -> set[str]:
    """The operations that some request was for."""
    patterns = [
        (known, re.compile(re.escape(known).replace(r"\{\}", "(?!search/)[^/]+"), re.IGNORECASE))
        for known in operations
    ]
    found = set()
    for request in {unquote(line.split("?")[0].strip().rstrip("/")) for line in requests}:
        found |= {known for known, pattern in patterns if pattern.fullmatch(request)}
    return found


def main():
    clone, *files = sys.argv[1:]
    _, commit = (FOLDER / "rest-contract").read_text().split()
    pages = read_contract(clone, commit)
    known = tomllib.loads((FOLDER / "contract-coverage.toml").read_text())["left-out"]
    done = called([line for file in files for line in Path(file).read_text().splitlines()], set(pages))

    problems = []
    listed = [name for group in known for name in group["operations"]]
    for name in sorted(pages.keys() - done - set(listed), key=by_address):
        problems.append(f"No test calls `{name}`, and it is not in the list")
    for name in listed:
        if name not in pages:
            problems.append(f"`{name}` is in the list, and not in the contract")
        elif name in done:
            problems.append(f"`{name}` is in the list, and a test calls it")

    print(f"The tests call {len(done)} of the {len(pages)} operations in the [contract]({URL}/tree/{commit}).")
    for group in known:
        print(f"\n**{group['reason']}**\n")
        for name in group["operations"]:
            links = [f"[{page}]({URL}/blob/{commit}/{page})" for page in sorted(pages.get(name, ()))]
            print(f"- `{name}` in {', '.join(links)}" if links else f"- `{name}`")
    if problems:
        print("\n**.github/contract-coverage.toml is not up to date**\n")
        print("\n".join(f"- {problem}" for problem in problems))
        sys.exit(1)


def by_address(name: str) -> list[str]:
    return name.split()[::-1]


if __name__ == "__main__":
    main()
