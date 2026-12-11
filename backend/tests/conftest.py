import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# Isola dados de teste fora do DATA_DIR real.
os.environ["DATA_DIR"] = str(BACKEND / ".test-data")
os.environ["DB_PATH"] = str(BACKEND / ".test-data" / "test.db")
os.environ["API_TOKEN"] = "test-token"


@pytest.fixture(scope="session", autouse=True)
def _fresh_test_db():
    """Reseta a DB de teste a cada execucao da suite.

    A test.db persistia entre runs e acumulava swaps/candles/candidatos/
    posicoes, deixando testes nao-deterministicos e cada vez mais lentos.
    """
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = Path(os.environ["DB_PATH"] + suffix)
        p.unlink(missing_ok=True)
    yield


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c
