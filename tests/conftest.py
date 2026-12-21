import pytest

from bayaz.db import database
from bayaz.seed import load_seed

# 15 starter verses plus 22 from the Ybayv7RvCXg reference mehfil.
SEED_VERSES = 37


@pytest.fixture
def conn(tmp_path):
    with database(tmp_path / "bayaz.db") as connection:
        yield connection


@pytest.fixture
def seeded(conn):
    assert load_seed(conn) == SEED_VERSES
    return conn
