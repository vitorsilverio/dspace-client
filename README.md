# dspace-client
[![PyPI version](https://img.shields.io/pypi/v/dspace-client)](https://pypi.org/project/dspace-client/)
[![CI](https://github.com/vitorsilverio/dspace-client/actions/workflows/ci.yml/badge.svg)](https://github.com/vitorsilverio/dspace-client/actions/workflows/ci.yml)

A Python client for the REST API of [DSpace](https://dspace.org), version 7 or later. It is tested on real DSpace 7, 8, 9
and 10 servers.

```
pip install dspace-client
```

```python
from dspace import DSpaceClient

client = DSpaceClient("https://demo.dspace.org/server/")
for hit in client.search("water", dso_type="item").hits:
    print(hit.object.name)
```

There is an `AsyncDSpaceClient` with the same methods, for
[programs with asyncio](https://github.com/vitorsilverio/dspace-client/blob/main/docs/guide.md#async).

With a login that is allowed to, it also creates and changes content:
```python
client.login("dspacedemo+admin@gmail.com", "dspace")

community = client.create_community({"dc.title": "Theses"})
collection = client.create_collection({"dc.title": "Physics"}, community)
item = client.create_item({"dc.title": "On light", "dc.contributor.author": ["Doe, Jane"]}, collection)

bundle = client.create_bundle(item)
client.upload_bitstream(bundle, "thesis.pdf")
```

**[Read the documentation](https://vitorsilverio.github.io/dspace-client/)**: the
[guide](https://vitorsilverio.github.io/dspace-client/guide/) shows how to use it, and the reference has every method.

## What it covers
The client follows the [DSpace REST Contract](https://github.com/DSpace/RestContract).

| Part of the contract | Version |
| --- | --- |
| Communities, collections, items, bundles and bitstreams, with upload and download | 0.4.0 |
| Search, facets, browse, and finding by handle or DOI | 0.4.0 |
| Metadata schemas and fields, and bitstream formats | 0.4.0 |
| Users, groups, permissions and researcher profiles, and login through a browser window | 0.6.0 |
| Submission, workflow, versions, relationships, vocabularies and external sources | 0.6.0 |
| Scripts and processes, statistics, reports, alerts, audit, subscriptions, requests for copies and feedback | 0.7.0 |
| ORCID, quality assurance, corrections, suggestions, COAR Notify, OAI harvesting, DOI and Signposting | 0.8.0 |
| All of the above with asyncio | 0.9.0 |
| The rest of the contract, and what the web interface of DSpace uses outside it, such as replacing files and feeds | 1.0.0 |

The checks compare the tests with the contract of DSpace 10. What no test calls on a real server, and why, is in
[contract-coverage.toml](https://github.com/vitorsilverio/dspace-client/blob/main/.github/contract-coverage.toml).

Programs that work with 1.0.0 will work with every 1.x version. The exceptions are the few methods that are
[outside the contract](https://vitorsilverio.github.io/dspace-client/guide/#outside-the-contract), because DSpace can
change what they use at any time.

## Logging in
`client.get_login_methods()` lists the login methods enabled on the server.

| Method | How to log in |
| --- | --- |
| `password`, `ldap` | `client.login(username, password)` |
| `shibboleth`, `oidc`, `orcid`, `saml` | `client.login_with_browser()`, which opens a window for it. Needs `pip install dspace-client[browser]` |
| `ip` | Nothing to do, the server recognizes the address |

## Development
[AGENTS.md](https://github.com/vitorsilverio/dspace-client/blob/main/AGENTS.md) has the rules of the project, for people
and for coding agents.
```
poetry install --all-extras
poetry run pytest            # offline, against a simulated server
poetry run pytest -m demo    # read-only, against demo.dspace.org
poetry run pytest -m server  # creates and deletes content on a local DSpace, see below
poetry run pytest -m browser # logs in to that DSpace with Chrome
poetry run pytest --async    # with AsyncDSpaceClient. It goes with the other options too
poetry run python scripts/make_async.py  # makes the async methods again, after changing the others
poetry run ruff check .
poetry run ruff format .
poetry run python scripts/check_licenses.py

poetry install --with docs
poetry run zensical serve    # the documentation, at http://localhost:8000
```

The `server` tests need Docker. This starts an empty DSpace at http://localhost:8080/server, which takes a minute or two
to answer, and removes it at the end:
```
docker compose -f tests/docker/docker-compose.yml up --detach
docker compose -f tests/docker/docker-compose.yml down --volumes
```
Set `DSPACE_VERSION=dspace-9_x` before the first command to use another version.

## License
[MIT](https://github.com/vitorsilverio/dspace-client/blob/main/LICENSE)
