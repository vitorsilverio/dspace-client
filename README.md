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

## Development
```
poetry install
poetry run pytest            # offline, against a simulated server
poetry run pytest -m demo    # read-only, against demo.dspace.org
poetry run ruff check .
poetry run ruff format .
poetry run python scripts/check_licenses.py
```
