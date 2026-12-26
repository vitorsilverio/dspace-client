---
name: update-contract
description: Follow a change in the DSpace REST Contract. Use it when the issue "The DSpace REST Contract changed" is open, when a new DSpace version comes out, or when someone asks if the library is up to date with the contract.
---

# Follow a change in the contract

`.github/rest-contract` has the branch and commit of the contract that the library was last checked against. A weekly
workflow compares it with the newest one, and opens an issue when they differ.

## 1. See what changed
```
git clone --quiet https://github.com/DSpace/RestContract /tmp/rest-contract
python scripts/check_contract.py /tmp/rest-contract
```
Nothing printed means that the library is up to date. Otherwise read the whole difference, not only the names of the files:
```
git -C /tmp/rest-contract diff "$(cut -d ' ' -f 2 .github/rest-contract)" origin/<newest branch> -- '*.md'
```

## 2. Sort the changes
For each one, decide which it is:
- **It doesn't affect the library:** wording, examples, or a part that a later milestone covers.
- **It changes a method that exists:** fix it now.
- **It is something new in a part that is already covered:** add it, with the `cover-contract-endpoint` skill.

A change that breaks older servers has to keep working on every DSpace version that the CI tests.

## 3. Follow a new DSpace version
When the branch is new, also add the version to the `server` job in `.github/workflows/checks.yml`, make it the default in
`tests/docker/docker-compose.yml`, and update the versions in the README.

## 4. Record it
Put the new branch and commit in `.github/rest-contract`, in the same pull request as the changes. The checks then say
which operations of the new contract no test calls: test them, or put them in `.github/contract-coverage.toml` with the
reason. Say in it what each
change was and what you did about it, and close the issue with `Closes #<number>`.
