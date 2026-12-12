import pytest

from bayaz.db import database
from bayaz.seed import load_seed


@pytest.fixture
def conn(tmp_path):
    with database(tmp_path / "bayaz.db") as connection:
        yield connection


@pytest.fixture
def seeded(conn):
    assert load_seed(conn) == 15
    return conn
