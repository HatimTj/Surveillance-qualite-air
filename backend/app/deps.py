"""Dependances FastAPI : authentification, autorisations, quotas."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.errors import ApiError
from backend.app.models import EtatStation, Role, SensorKey, User
from backend.app.rate_limit import check_rate_limit
from backend.app.security import decode_access_token
from backend.repositories import stations as repo_stations
from backend.repositories import users as repo_users

bearer_scheme = HTTPBearer(auto_error=False, description="Jeton JWT obtenu via POST /api/v1/auth/login")

__all__ = [
    "get_db",
    "utilisateur_courant",
    "exiger_roles",
    "exiger_administrateur",
    "cle_capteur_courante",
    "quota_api",
    "quota_connexion",
]


def _identite_requete(request: Request) -> str:
    return request.client.host if request.client else "inconnu"


# --------------------------------------------------------------------------- #
# Quotas
# --------------------------------------------------------------------------- #
def _appliquer_quota(identite: str, limite: int, fenetre: int) -> None:
    autorise, retry_after = check_rate_limit(identite, limite, fenetre)
    if not autorise:
        raise ApiError(
            429,
            "RATE_LIMIT_EXCEEDED",
            f"Quota dépassé : maximum {limite} requêtes par {fenetre} secondes. "
            f"Nouvelle tentative possible dans {retry_after} s.",
            [{"retry_after_secondes": retry_after}],
        )


def quota_api(request: Request) -> None:
    _appliquer_quota(
        f"api:{_identite_requete(request)}", settings.rate_limit_api, settings.rate_limit_api_window
    )


def quota_connexion(request: Request) -> None:
    _appliquer_quota(
        f"login:{_identite_requete(request)}",
        settings.rate_limit_login,
        settings.rate_limit_login_window,
    )


# --------------------------------------------------------------------------- #
# Comptes humains (JWT)
# --------------------------------------------------------------------------- #
def utilisateur_courant(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise ApiError(401, "UNAUTHORIZED", "Jeton d'authentification absent.")
    charge = decode_access_token(credentials.credentials)
    if charge is None:
        raise ApiError(401, "UNAUTHORIZED", "Jeton invalide ou expire.")
    utilisateur = repo_users.get_by_username(db, str(charge["sub"]))
    if utilisateur is None or not utilisateur.actif:
        raise ApiError(401, "UNAUTHORIZED", "Compte inconnu ou désactivé.")
    return utilisateur


def exiger_roles(*roles: str) -> Callable[[User], User]:
    autorises = set(roles)

    def _verifier(utilisateur: User = Depends(utilisateur_courant)) -> User:
        if utilisateur.role not in autorises:
            raise ApiError(
                403,
                "FORBIDDEN",
                "Role insuffisant pour cette operation. "
                f"Roles autorises : {', '.join(sorted(autorises))}.",
            )
        return utilisateur

    return _verifier


exiger_administrateur = exiger_roles(Role.ADMINISTRATEUR.value)
exiger_operateur = exiger_roles(Role.OPERATEUR.value, Role.ADMINISTRATEUR.value)


# --------------------------------------------------------------------------- #
# Capteurs (cle d'API dediee)
# --------------------------------------------------------------------------- #
def cle_capteur_courante(
    x_api_key: str | None = Header(
        default=None,
        alias="X-API-Key",
        description="Clé propre au capteur, distincte des comptes humains.",
    ),
    db: Session = Depends(get_db),
) -> SensorKey:
    if not x_api_key:
        raise ApiError(401, "API_KEY_MANQUANTE", "En-tête X-API-Key absent.")
    if len(x_api_key) > 256:
        raise ApiError(401, "API_KEY_INVALIDE", "Clé capteur invalide.")

    cle = repo_stations.resoudre_cle(db, x_api_key)
    if cle is None:
        # Identifiant inconnu : message volontairement non discriminant.
        raise ApiError(401, "API_KEY_INVALIDE", "Clé capteur inconnue ou révoquée.")
    if not cle.actif:
        raise ApiError(403, "API_KEY_REVOQUEE", "Cette clé capteur à été révoquée.")

    _appliquer_quota(
        f"capteur:{cle.prefixe}", settings.rate_limit_sensor, settings.rate_limit_sensor_window
    )

    station = cle.station
    if station is None:
        raise ApiError(404, "STATION_INCONNUE", "La station associee à la clé n'existe plus.")
    if station.etat == EtatStation.INACTIVE.value:
        raise ApiError(403, "STATION_INACTIVE", f"La station {station.code} est inactive.")

    # La persistance de cette trace est validee par le commit de l'endpoint.
    repo_stations.marquer_utilisation(db, cle)
    return cle
