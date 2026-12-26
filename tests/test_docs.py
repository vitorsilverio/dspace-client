"""Runs the examples in the documentation, so they keep working."""

import os
import re
from pathlib import Path

import pytest

from dspace import AsyncDSpaceClient
from dspace.dspace_client import DSpaceClient

ROOT = Path(__file__).parent.parent
PAGES = ["README.md", "docs/guide.md"]


def examples(page: str) -> str:
    """The Python blocks of a page, in order, with every line where it is in the page."""
    lines = (ROOT / page).read_text(encoding="utf-8").splitlines()
    inside = False
    code = []
    for line in lines:
        fence = line.startswith("```")
        code.append(line if inside and not fence else "")
        if fence:
            inside = not inside and line == "```python"
    return "\n".join(code)


@pytest.mark.parametrize("page", PAGES)
def test_mentions_only_methods_that_exist(page):
    methods = set(re.findall(r"(?<![\w-])(?:async_)?client\.(\w+)", (ROOT / page).read_text(encoding="utf-8")))
    client_attributes = {*dir(AsyncDSpaceClient), "api_info"}
    assert methods
    assert methods <= client_attributes


@pytest.mark.parametrize("page", PAGES)
def test_links_between_pages(page):
    text = (ROOT / page).read_text(encoding="utf-8")
    text = text.replace("https://github.com/vitorsilverio/dspace-client/blob/main/", str(ROOT) + "/")
    for link in re.findall(r"\]\(([^)#]+)[^)]*\)", text):
        if not link.startswith("http"):
            assert (ROOT / page).parent.joinpath(link).exists(), link


def test_the_site_has_every_method():
    reference = "".join(page.read_text(encoding="utf-8") for page in ROOT.glob("docs/reference/*.md"))
    for part in DSpaceClient.__mro__[:-1]:
        assert f"::: {part.__module__}.{part.__name__}\n" in reference


def test_the_guide_lists_what_is_outside_the_contract():
    guide = (ROOT / "docs/guide.md").read_text(encoding="utf-8")
    listed = set(re.findall(r"^\| `client\.(\w+)`", guide, re.MULTILINE))
    outside = {
        name for name in dir(DSpaceClient) if "not in the REST Contract" in (getattr(DSpaceClient, name).__doc__ or "")
    }
    assert listed == outside


@pytest.mark.server
@pytest.mark.parametrize("page", PAGES)
def test_examples_run(page, tmp_path, monkeypatch):
    code = examples(page)
    code = code.replace(
        "https://demo.dspace.org/server/", os.environ.get("DSPACE_URL", "http://localhost:8080/server/")
    )
    code = code.replace('"dspacedemo+admin@gmail.com", "dspace"', '"admin@example.org", "admin"')
    assert "demo" not in code
    monkeypatch.chdir(tmp_path)
    Path("thesis.pdf").write_bytes(b"%PDF-1.4")
    exec(compile(code, page, "exec"), {})
