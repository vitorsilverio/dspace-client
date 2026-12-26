---
name: cover-contract-endpoint
description: Add an operation or a group of endpoints of the DSpace REST Contract to the client, from reading the contract to the tests and the documentation. Use it for any new DSpaceClient method, or to fix one that does not match the contract.
---

# Cover an endpoint of the contract

Read `AGENTS.md` first. These are the steps in order.

## 1. Read the contract
```
git clone --quiet https://github.com/DSpace/RestContract /tmp/rest-contract
git -C /tmp/rest-contract checkout --quiet "$(cut -d ' ' -f 2 .github/rest-contract)"
```
`endpoints.md` lists the pages. Read the whole page, and list its operations: main endpoint, linked entities, search
methods, create, update, patch and delete. Note the parameters, the content type, the status codes and who may do it.

The page may say that an operation is unsupported. Leave those out.

## 2. Compare with the server
The code is in `dspace-server-webapp/src/main/java/org/dspace/app/rest` of https://github.com/DSpace/DSpace:
- `repository/<Name>RestRepository.java`: list, get, create, update and delete, and the `@SearchRestMethod` searches
- `*Controller.java`: everything else
- `model/<Name>Rest.java`: the properties

Look for what the contract doesn't tell: properties that can be null, operations that don't exist, and permissions. To know
since which version something exists, look at the `dspace-7_x` to `dspace-10_x` branches.

## 3. Look at real answers
Start the DSpace in `tests/docker` as the README says, and call the endpoint. Copy the shape of the real answer into the
model and the unit test, not the example in the contract.

## 4. Write the method
Follow the conventions in `AGENTS.md`, and use the helpers in `dspace/_http.py`:

| The server | Helper |
| --- | --- |
| returns a list in pages | `_get_page` |
| returns an object | `_get` |
| answers 204 when there is nothing | `_get_optional` |
| takes JSON | `_post`, `_put` |
| takes JSON Patch | `_patch` |
| takes a `text/uri-list` | `_send_links` |
| anything else | `_request` |

A list of a new type of object also needs its name in `DSpaceObjectList`.

Then make the async version with `poetry run python scripts/make_async.py`.

## 5. Test it
1. Unit: in `tests/`, with `server.replies` for the answers and `server.last` for what was sent.
2. Server: in `tests/test_server.py`, create, read, change and delete. If an older DSpace doesn't have it, skip the test
   for that version and say it in the docstring.
3. Demo: in `tests/test_demo.py`, a check that only reads.

Take the operations out of `.github/contract-coverage.toml`, and compare it with the tests:
```
poetry run pytest -m server --requests /tmp/requests
poetry run python scripts/check_coverage.py /tmp/rest-contract /tmp/requests
```

Run the server tests on the oldest and the newest DSpace, with and without `--async`, with `DSPACE_VERSION=dspace-7_x` and `dspace-10_x`. The CI runs
all of them.

## 6. Document it
Write the docstrings, an example in `docs/guide.md`, and the line in the README table.

## 7. Open the pull request
List the operations covered, the ones left out and why, and where the servers and the contract differ.
