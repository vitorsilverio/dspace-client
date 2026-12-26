DSpace rest client for v7 or above
=====================================
[![PyPI version](https://badge.fury.io/py/dspace-client.svg)](https://badge.fury.io/py/dspace-client)
## Using
```
pip install dspace-client
```
on code:
```python
from dspace import DSpaceClient

client = DSpaceClient("https://demo.dspace.org/server/")
client.login("dspacedemo+admin@gmail.com", "dspace")
print(client.get_items())
```

The client follows the [DSpace REST Contract](https://github.com/DSpace/RestContract).

### Communities, collections and items
```python
from dspace import SearchFilter

community = client.create_community({"dc.title": "Theses"})
collection = client.create_collection({"dc.title": "Physics"}, community)
item = client.create_item({"dc.title": "On light", "dc.contributor.author": ["Doe, Jane"]}, collection)

bundle = client.create_bundle(item)
file = client.upload_bitstream(bundle, "thesis.pdf")
client.download_bitstream(file, "copy.pdf")

results = client.search("light", dso_type="item", filters=[SearchFilter(name="author", value="Doe, Jane")])
for hit in client.iterate(results):
    print(hit.object.name)
```

Methods that return a list give one page. `client.iterate(page)` goes through the results of that page and the next ones.
Methods that take an object also take its uuid or id.

### Logging in
`client.get_login_methods()` lists the login methods enabled on the server.

| Method | How to log in |
| --- | --- |
| `password`, `ldap` | `client.login(username, password)` |
| `shibboleth`, `oidc`, `orcid`, `saml` | Log in with a browser at the method's `location`, then `client.login_with_token(token)` with the value of the `Authorization-cookie` cookie that DSpace sets |
| `ip` | Nothing to do, the server recognizes the address |

## Goals
- [ ] Implement all endpoints on DSpace Rest Contract
- [ ] Configurable by default
- [ ] All authentication methods
- [ ] Async support

## Features
- Authentication using login/password, or a token from a browser login
- Autorefresh token
- Auto XSRF token
- Objects are pydantic friendly not dicts
- Communities, collections, items, bundles and bitstreams: read, create, change and delete, with upload and download
- Search with filters and facets, browse, and find by handle or DOI
- Metadata schemas and fields, and bitstream formats

## Development
```
poetry install
poetry run pytest            # offline, against a simulated server
poetry run pytest -m demo    # read-only, against demo.dspace.org
poetry run pytest -m server  # creates and deletes content on a local DSpace, see below
poetry run ruff check .
poetry run ruff format .
poetry run python scripts/check_licenses.py
```

The `server` tests need Docker. This starts an empty DSpace at http://localhost:8080/server, which takes a minute or two
to answer, and removes it at the end:
```
docker compose -f tests/docker/docker-compose.yml up --detach
docker compose -f tests/docker/docker-compose.yml down --volumes
```
Set `DSPACE_VERSION=dspace-9_x` before the first command to use another version.
