import socket
from pathlib import Path

import pytest

from osutk import local, offline
from osutk.fixtures import make_all
from osutk.store import connect


@pytest.fixture(autouse=True)
def no_outside_network(monkeypatch):
    """Every test fails if code tries to reach anything other than loopback."""
    real = socket.socket.connect

    def guarded(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise AssertionError(f"unexpected network connection to {address}")
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture(scope="session")
def fx(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("fixtures")
    make_all(out)
    return out


@pytest.fixture()
def conn(tmp_path):
    c = connect(tmp_path / "t.sqlite")
    yield c
    c.close()


@pytest.fixture()
def loaded(tmp_path, fx):
    db = tmp_path / "loaded.sqlite"
    c = connect(db)
    offline.import_dumps(c, [fx / "dump"])
    local.scan(c, fx / "osu_install")
    yield c, db
    c.close()
