from importlib.metadata import version

import casefile


def test_version_matches_package_metadata() -> None:
    assert casefile.__version__ == version("casefile")
