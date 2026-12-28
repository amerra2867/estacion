"""Pytest glue: hermetic guarantees that must hold per-test, whatever import
order pytest picks. The heavy lifting (temp data dir, stub lanes, shared
ephemeral server) lives in _bootstrap so `unittest discover` stays green too."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _bootstrap as H  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _hermetic_isolation():
    """No test inherits another's tier buckets; the server is up and stubbed."""
    H.get_server()
    H.reset_tier()
    yield
    H.reset_tier()
