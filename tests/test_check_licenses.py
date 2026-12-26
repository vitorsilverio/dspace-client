from email.message import Message

import pytest
from check_licenses import is_allowed
from check_licenses import license_of


def metadata(*headers):
    message = Message()
    for name, value in headers:
        message[name] = value
    return message


@pytest.mark.parametrize(
    "expression, allowed",
    [
        ("MIT", True),
        ("MPL-2.0", True),
        ("MIT OR Apache-2.0", True),
        ("Apache-2.0 OR GPL-3.0-only", True),
        ("MIT AND GPL-3.0-only", False),
        ("MIT AND (Apache-2.0 OR BSD-2-Clause)", True),
        ("MPL-2.0 AND (MIT OR GPL-3.0-only)", False),  # mixed expressions need a person to look
        ("Mozilla Public License 2.0 (MPL 2.0)", True),
        ("GPL-3.0-only", False),
        ("unknown", False),
    ],
)
def test_is_allowed(expression, allowed):
    assert is_allowed(expression) is allowed


def test_license_of_prefers_the_spdx_expression():
    assert (
        license_of(
            metadata(
                ("License-Expression", "MIT"),
                ("Classifier", "License :: OSI Approved :: BSD License"),
            )
        )
        == "MIT"
    )


def test_license_of_falls_back_to_classifiers_then_to_the_free_text():
    assert license_of(metadata(("Classifier", "License :: OSI Approved :: MIT License"))) == "MIT License"
    assert license_of(metadata(("License", "BSD-3-Clause"))) == "BSD-3-Clause"
    assert license_of(metadata()) == "unknown"
