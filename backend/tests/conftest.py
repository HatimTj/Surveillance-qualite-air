"""Fixtures communes.

La base de test est un fichier SQLite temporaire, distinct de la base de
demonstration : aucun test ne touche aux donnees de l'application.
Les variables d'environnement sont definies AVANT l'import de l'application,
car la configuration et le moteur sont construits a l'import.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_REPERTOIRE_TEST = Path(tempfile.mkdtemp(prefix="airquality-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_REPERTOIRE_TEST / 'test.db'}"
os.environ["JWT_SECRET_KEY"] = "cle-de-test-uniquement-non-secrete"
os.environ["ENVIRONMENT"] = "test"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["BOOTSTRAP_ADMIN_USERNAME"] = "admin_test"
os.environ["BOOTSTRAP_ADMIN_PASSWORD"] = "AdminTest#2026"
os.environ["BOOTSTRAP_OPERATOR_USERNAME"] = "operateur_test"
os.environ["BOOTSTRAP_OPERATOR_PASSWORD"] = "OperateurTest#2026"

from fastapi.testclient import TestClient  # noqa: E402

from backend.app.database import SessionLocal, engine  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import Base  # noqa: E402
from backend.app.rate_limit import reset_rate_limits  # noqa: E402

ADMIN = (os.environ["BOOTSTRAP_ADMIN_USERNAME"], os.environ["BOOTSTRAP_ADMIN_PASSWORD"])
OPERATEUR = (os.environ["BOOTSTRAP_OPERATOR_USERNAME"], os.environ["BOOTSTRAP_OPERATOR_PASSWORD"])


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def _quotas_propres():
    """Chaque test repart avec des compteurs de quota vides."""
    reset_rate_limits()
    yield
    reset_rate_limits()


@pytest.fixture(scope="session")
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def _jeton(client: TestClient, identifiants: tuple[str, str]) -> str:
    reponse = client.post(
        "/api/v1/auth/login", json={"username": identifiants[0], "password": identifiants[1]}
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["data"]["access_token"]


@pytest.fixture
def entetes_admin(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {_jeton(client, ADMIN)}"}


@pytest.fixture
def entetes_operateur(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {_jeton(client, OPERATEUR)}"}


@pytest.fixture
def compteur(request) -> str:
    """Suffixe unique par test : evite les collisions de codes de station."""
    return str(abs(hash(request.node.nodeid)) % 10_000_000)


@pytest.fixture
def station(client: TestClient, entetes_admin: dict[str, str], compteur: str) -> dict:
    code = f"TST-{compteur}"
    reponse = client.post(
        "/api/v1/stations",
        headers=entetes_admin,
        json={
            "code": code,
            "nom": f"Station de test {compteur}",
            "zone": "Zone de test",
            "latitude": 34.0,
            "longitude": -6.84,
            "etat": "active",
        },
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()["data"]


@pytest.fixture
def cle_capteur(client: TestClient, entetes_admin: dict[str, str], station: dict) -> str:
    reponse = client.post(
        f"/api/v1/stations/{station['code']}/cles",
        headers=entetes_admin,
        json={"libelle": "Capteur de test"},
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()["data"]["cle"]


@pytest.fixture
def entetes_capteur(cle_capteur: str) -> dict[str, str]:
    return {"X-API-Key": cle_capteur}
