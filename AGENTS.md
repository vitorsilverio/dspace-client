# Working on dspace-client

A Python client for the DSpace REST API. The goal is to cover the whole REST contract and to work on real servers, as the
base for a GUI and for automation. Follow these rules whether you are a person or a coding agent.

## The contract comes first
The [DSpace REST Contract](https://github.com/DSpace/RestContract) says what this library has to do.

- Read the contract page of an endpoint before you write or change its method. Don't work from memory, from this code or
  from another client.
- Read it at the commit in `.github/rest-contract`, on the branch of the current DSpace version. `main` has changes that no
  release has yet.
- Every method follows an operation in the contract. If an operation is left out, say so in the pull request.
- The exception is what [dspace-angular](https://github.com/DSpace/dspace-angular) uses and the contract doesn't have. The
  docstring says "This is not in the REST Contract.", and the method is in the list of "Outside the contract" in the guide.
- Servers don't always do what the contract says. When they differ, check the
  [server code](https://github.com/DSpace/DSpace/tree/main/dspace-server-webapp), do what works on real servers, and leave
  a comment that says how they differ.
- A workflow opens an issue when the contract changes. The `update-contract` skill says how to handle it.

## Every change is tested
| Tests | Command | What they are for |
| --- | --- | --- |
| Unit | `poetry run pytest` | What is sent and how the answer is read, against the simulated server in `tests/conftest.py`. No network |
| Demo | `poetry run pytest -m demo` | That it reads real content on [demo.dspace.org](https://demo.dspace.org) |
| Server | `poetry run pytest -m server` | Creating, changing and deleting on a disposable DSpace in Docker. The README says how to start it |
| Browser | `poetry run pytest -m browser` | Logging in to that DSpace through a small OpenID provider, with a real browser |

- Every test runs with both clients: `--async` puts `AsyncDSpaceClient` in the place of `DSpaceClient`. Write it for the
  ordinary one. What only the async one has is in `tests/test_async.py`.
- The checks of DSpace 10 compare what the tests call with the operations of the contract. When you add an operation, take
  it out of `.github/contract-coverage.toml`. When one can't be tested, put it there, with the reason.
- A new method needs a unit test when it does more than pass its arguments along, and always a check on a real server:
  reads in `tests/test_demo.py`, everything in `tests/test_server*.py`.
- A bug fix starts with a test that fails because of the bug.
- The simulated server only knows what we told it. Don't call something done until it ran on a real one.
- The demo site is shared by everyone. Only read from it, and never call `logout()` there, because that ends the sessions
  of everyone who uses the same account. Its content changes, so don't expect a specific item.
- Never skip or loosen a test to make the checks pass.

If you can't reach the demo site or run Docker, say so in the pull request and let the CI run those tests.

## The documentation is part of the change
The library has to be easy to use for someone who never read the contract. All documentation is in English, in plain and
short sentences.

- Every public class and method has a docstring, and the linter checks it. Say what a person gets or what changes, not
  which endpoint is called. Mention what would surprise them: who may do it, what is lost, or which DSpace version it needs.
- Something new to do with the library goes in `docs/guide.md`, with an example. The examples of the guide and the README
  run in the tests, in order, so they must work.
- The [site](https://vitorsilverio.github.io/dspace-client/) has the README, the guide and a reference made from the
  docstrings, and is published when `main` changes. A new module needs a page in `docs/reference` and in `mkdocs.yml`.
- Update the table of what is covered in the README.

## Code
- `dspace/_http.py`: requests, login, CSRF token, pages and errors. Everything goes through it.
- `dspace/content.py`, `discovery.py`, `registries.py`, `access.py`, `submission.py`, `workflow.py`, `relations.py`,
  `vocabularies.py`, `administration.py`, `statistics.py`, `contact.py`, `orcid.py`,
  `quality.py` and `interoperability.py`: one mixin for each area of the contract. A new area gets a new module, in both
  clients.
- `dspace/_async`: the same methods with `await`. `scripts/make_async.py` makes them from the modules above, so never change
  them by hand. Run it after each change, and add what it made to the commit. It stops at code that it can't turn into
  async, such as a generator expression that asks the server for something: use a list or a `for` instead.
- `dspace/dspace_client.py` and `dspace/async_client.py`: the two clients. They join the mixins and say how to connect.
- `dspace/_browser.py`: the login in a browser window. It is the only place that uses Playwright, which is optional.
- `dspace/dspace_objects.py`: the pydantic models. A property that some server leaves out or sends as null is optional.

Conventions:
- Method names say the action and the object: `get_`, `find_` (a search), `create_`, `update_`, `replace_` and `delete_`.
- An argument for an object takes the object or its uuid or id (`Ref`), and goes into a path through `ref_id`.
- A list returns a page and takes `page` and `size`. Something that may not exist returns `None`.
- Property names stay as the server writes them, such as `archivedItemsCount`.
- Programs that work with 1.0.0 have to work with every 1.x version. Don't remove or rename a public method, argument or
  property, and give new arguments a default value. Changes that break something wait for 2.0.0.

## Before a pull request
```
poetry run ruff format .
poetry run ruff check .
poetry run python scripts/make_async.py
poetry run pytest
poetry run pytest --async
poetry run python scripts/check_licenses.py
```
- Work on a branch, and open a pull request with the milestone of its version. The maintainer reviews and merges it.
- A new dependency needs a license compatible with MIT, and a good reason: the library should stay light.
- The pull request with the main part of a version also sets its number in `pyproject.toml`. Don't create a release or
  publish to PyPI: the maintainer decides when. The tag of a release has to be the version in `pyproject.toml`, or nothing
  is published.

## Releases of dependency updates
When the checks pass, the CI merges the updates of Dependabot and starts `release-updates.yml`, which can make a release by
itself. These are the only releases that the maintainer doesn't make.
- It releases when `[tool.poetry.dependencies]` accepts other versions of what the package needs, extras included. An update
  of only `poetry.lock`, of the tests or of the actions changes nothing for who installs the package.
- `versioning-strategy` in `.github/dependabot.yml` is `auto`: in a library, Dependabot only changes a range that doesn't
  accept the new version, and keeps the old ones. It takes the project for a library when the `description` in
  `pyproject.toml` is the one on PyPI, so change that text only in the pull request of a version. GitHub refuses the file
  when the value is `widen`, which it doesn't have for Python. The page of Dependabot in the dependency graph has the
  errors of the file.
- It doesn't when the update can go out with a planned version: the version or the code in `main` was not released yet, or an
  open pull request has a newer version.
- The new number is the last release with one more in the last part. After the release, the workflow pushes the commit with
  it to `main`. If `main` changed in those seconds or is protected, that step fails and `main` stays behind. Then take the
  number of the next version from the [last release](https://github.com/vitorsilverio/dspace-client/releases/latest).
- `scripts/release_updates.py` decides, by comparing `main` with the last release. If something failed on the way, run
  "Release updates" again on `main`. If there is a release but the package is not on PyPI, run "Upload Python Package" on
  its tag.
- The updates of the actions wait for the maintainer, because the token of a workflow may not change workflows.

## Skills
Step-by-step instructions for agents are in `.claude/skills`:
- `cover-contract-endpoint`: add an operation of the contract to the client.
- `update-contract`: follow a change in the contract.
