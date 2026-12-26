from unittest.mock import patch

from bayaz.cli import main
from bayaz.db import database
from bayaz.domain.repository import stats
from conftest import SEED_VERSES


def test_start_creates_local_notebook_once(tmp_path, monkeypatch):
    path = tmp_path / "new" / "bayaz.db"
    monkeypatch.setenv("BAYAZ_DB_PATH", str(path))
    with patch("uvicorn.run") as run:
        assert main(["start"]) == 0
        run.assert_called_once_with("bayaz.app:app", host="127.0.0.1", port=8742)
        with database(path) as conn:
            assert stats(conn)["verses"] == SEED_VERSES
        with patch("bayaz.cli.load_seed") as seed:
            assert main(["start", "--port", "8743"]) == 0
            seed.assert_not_called()
        run.assert_called_with("bayaz.app:app", host="127.0.0.1", port=8743)


def test_start_leaves_an_existing_personal_library_alone(tmp_path, monkeypatch):
    path = tmp_path / "existing.db"
    monkeypatch.setenv("BAYAZ_DB_PATH", str(path))
    assert main(["capture", "--roman", "My first line"]) == 0
    with patch("uvicorn.run"):
        assert main(["start"]) == 0
    with database(path) as conn:
        assert stats(conn)["verses"] == 1
        assert conn.execute("SELECT text FROM reading_line").fetchone()[0] == "My first line"


def test_serve_does_not_seed(tmp_path, monkeypatch):
    path = tmp_path / "empty.db"
    monkeypatch.setenv("BAYAZ_DB_PATH", str(path))
    with patch("uvicorn.run") as run:
        assert main(["serve", "--host", "localhost"]) == 0
        run.assert_called_once_with("bayaz.app:app", host="localhost", port=8742)
    assert not path.exists()
