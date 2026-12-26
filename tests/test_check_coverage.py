import subprocess
import sys

import check_coverage
import pytest

PAGE = """# Items
## Main Endpoint
**/api/core/items**

Everything. See [the communities](communities.md) at /api/core/communities for more.

**GET /api/core/items/<:uuid>/bundles?name=<:name>**

**DELETE /api/core/items/<:uuid>**

**PUT /api/core/items/<:uuid>/mappedCollections**

_Unsupported._ Use POST.

### GET /api/core/items/search/byName?q=<:text>[&page=<:number>]
```
curl -i -X PATCH \\
  "https://demo.dspace.org/server/api/core/items/1911e8a4-6939-490c-b58b-a5d70f8d91fb" -d "[]"
```
"""
OPERATIONS = {
    "GET /api/core/items",
    "GET /api/core/items/{}/bundles",
    "DELETE /api/core/items/{}",
    "GET /api/core/items/search/byName",
    "PATCH /api/core/items/{}",
}


def test_reading_a_page():
    assert check_coverage.read_operations(PAGE) == OPERATIONS


def test_what_was_called():
    requests = ["GET /api/core/items?size=1", "GET /api/core/items/search/byName?q=x", "PATCH /api/core/items/a%2Fb"]
    assert check_coverage.called(requests, OPERATIONS) == OPERATIONS - {
        "GET /api/core/items/{}/bundles",
        "DELETE /api/core/items/{}",
        "PATCH /api/core/items/{}",
    }
    assert check_coverage.called(["DELETE /api/core/items/1/"], OPERATIONS) == {"DELETE /api/core/items/{}"}


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    def git(*args):
        command = ["git", "-C", str(tmp_path), "-c", "user.name=x", "-c", "user.email=x", *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    git("init")
    (tmp_path / "items.md").write_text(PAGE)
    git("add", "items.md")
    git("commit", "-m", "Items")
    (tmp_path / "rest-contract").write_text(f"dspace-10_x {git('rev-parse', 'HEAD')}\n")
    monkeypatch.setattr(check_coverage, "FOLDER", tmp_path)

    def run(requests, left_out):
        (tmp_path / "requests").write_text("\n".join(requests))
        (tmp_path / "contract-coverage.toml").write_text(f'[[left-out]]\nreason = "Later"\noperations = {left_out}\n')
        monkeypatch.setattr(sys, "argv", ["check_coverage.py", str(tmp_path), str(tmp_path / "requests")])
        try:
            check_coverage.main()
            return True, capsys.readouterr().out
        except SystemExit:
            return False, capsys.readouterr().out

    return run


def test_report(run):
    requests = ["GET /api/core/items", "GET /api/core/items/1/bundles", "GET /api/core/items/search/byName"]
    good, report = run(requests, ["DELETE /api/core/items/{}", "PATCH /api/core/items/{}"])
    assert good
    assert "call 3 of the 5 operations" in report
    assert "- `DELETE /api/core/items/{}` in [items.md]" in report


def test_a_list_that_is_not_up_to_date(run):
    good, report = run(["DELETE /api/core/items/1"], ["DELETE /api/core/items/{}", "GET /api/core/things"])
    assert not good
    assert "`DELETE /api/core/items/{}` is in the list, and a test calls it" in report
    assert "`GET /api/core/things` is in the list, and not in the contract" in report
    assert "No test calls `GET /api/core/items`" in report
