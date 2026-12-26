"""Fail when an installed package has a license not known to be compatible with MIT.

Run it in the project's environment: it checks every package there, which means the
runtime, test and transitive dependencies.
"""

import re
import sys
from importlib.metadata import distributions

ALLOWED = {
    # SPDX identifiers
    "0BSD",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "MIT",
    "MIT-0",
    "PSF-2.0",
    # Weak copyleft: fine for a dependency we do not modify or bundle (certifi)
    "MPL-2.0",
    # The same licenses as trove classifiers
    "Apache Software License",
    "BSD License",
    "ISC License (ISCL)",
    "MIT License",
    "Mozilla Public License 2.0 (MPL 2.0)",
    "Python Software Foundation License",
}


def license_of(metadata) -> str:
    if expression := metadata.get("License-Expression"):
        return expression
    classifiers = [
        c.split(" :: ")[-1]
        for c in metadata.get_all("Classifier", [])
        if c.startswith("License ::") and c != "License :: OSI Approved"
    ]
    if classifiers:
        return " AND ".join(classifiers)
    return (metadata.get("License") or "").strip().split("\n")[0] or "unknown"


def is_allowed(license_expression: str) -> bool:
    names = [n.strip() for n in re.split(r" (?:AND|OR) ", license_expression)]
    names = [n if n in ALLOWED else n.strip("() ") for n in names]
    if " OR " in license_expression and " AND " not in license_expression:
        return any(n in ALLOWED for n in names)
    return all(n in ALLOWED for n in names)


def main() -> int:
    refused = 0
    for dist in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
        found = license_of(dist.metadata)
        ok = is_allowed(found)
        refused += not ok
        print(f"{'ok     ' if ok else 'REFUSED'} {dist.metadata['Name']} {dist.version}: {found}")
    if refused:
        print(f"\n{refused} package(s) need a license review before being used.", file=sys.stderr)
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
