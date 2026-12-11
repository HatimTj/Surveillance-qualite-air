"""Authentification et gestion des comptes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from backend.app.deps import (
    exiger_administrateur,
    get_db,
    quota_api,
    quota_connexion,
    utilisateur_courant,
)
from backend.app.errors import ApiError, ok
from backend.app.models import User
from backend.app.security import create_access_token, verify_password
from backend.repositories import journal as repo_journal
from backend.repositories import users as repo_users
from backend.schemas.auth import CreationUtilisateur, DemandeConnexion, Jeton, Profil
from backend.schemas.common import Enveloppe

router = APIRouter(prefix="/api/v1/auth", tags=["Authentification"])


@router.post(
    "/login",
    summary="Obtenir un jeton JWT",
    response_model=Enveloppe[Jeton],
    dependencies=[Depends(quota_connexion)],
)
def connexion(donnees: DemandeConnexion, request: Request, db: Session = Depends(get_db)) -> dict:
    utilisateur = repo_users.get_by_username(db, donnees.username)
    # Message unique pour ne pas reveler l'existence d'un compte.
    if utilisateur is None or not verify_password(donnees.password, utilisateur.password_hash):
        repo_journal.tracer(
            db,
            acteur=donnees.username,
            action="connexion",
            resultat="echec",
            ressource=request.url.path,
        )
        db.commit()
        raise ApiError(401, "IDENTIFIANTS_INVALIDES", "Nom d'utilisateur ou mot de passe incorrect.")
    if not utilisateur.actif:
        raise ApiError(403, "COMPTE_DESACTIVE", "Ce compte est désactivé.")

    jeton, duree = create_access_token(utilisateur.username, utilisateur.role)
    repo_journal.tracer(
        db,
        acteur=utilisateur.username,
        action="connexion",
        resultat="succes",
        ressource=request.url.path,
    )
    db.commit()
    return ok(
        {
            "access_token": jeton,
            "token_type": "bearer",
            "expires_in": duree,
            "role": utilisateur.role,
            "username": utilisateur.username,
        },
        "Authentification réussie",
    )


@router.get(
    "/me",
    summary="Profil du compte connecte",
    response_model=Enveloppe[Profil],
    dependencies=[Depends(quota_api)],
)
def profil(utilisateur: User = Depends(utilisateur_courant)) -> dict:
    return ok(
        {"username": utilisateur.username, "role": utilisateur.role, "actif": utilisateur.actif},
        "Profil récupère",
    )


@router.post(
    "/utilisateurs",
    status_code=status.HTTP_201_CREATED,
    summary="Créer un compte (administrateur)",
    response_model=Enveloppe[Profil],
    dependencies=[Depends(quota_api)],
)
def creer_utilisateur(
    donnees: CreationUtilisateur,
    db: Session = Depends(get_db),
    administrateur: User = Depends(exiger_administrateur),
) -> dict:
    if repo_users.get_by_username(db, donnees.username) is not None:
        raise ApiError(409, "UTILISATEUR_EXISTANT", "Ce nom d'utilisateur est déjà pris.")
    utilisateur = repo_users.create(db, donnees.username, donnees.password, donnees.role)
    repo_journal.tracer(
        db,
        acteur=administrateur.username,
        action="creation_utilisateur",
        resultat="succes",
        ressource=f"user:{utilisateur.username}",
    )
    db.commit()
    return ok(
        {"username": utilisateur.username, "role": utilisateur.role, "actif": utilisateur.actif},
        "Compte créé",
    )


@router.get(
    "/utilisateurs",
    summary="Lister les comptes (administrateur)",
    response_model=Enveloppe[list[Profil]],
    dependencies=[Depends(quota_api)],
)
def lister_utilisateurs(
    db: Session = Depends(get_db),
    _: User = Depends(exiger_administrateur),
) -> dict:
    comptes = [
        {"username": u.username, "role": u.role, "actif": u.actif, "created_at": u.created_at}
        for u in repo_users.list_all(db)
    ]
    return ok(comptes, f"{len(comptes)} compte(s)")
