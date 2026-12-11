"""Configuration centralisee de la plateforme.

Aucun secret n'est code en dur : toutes les valeurs sensibles proviennent de
variables d'environnement (fichier .env non versionne, cf. .env.example).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Application ---
    app_name: str = "Plateforme intelligente de surveillance de la qualité de l'air"
    app_version: str = "1.0.0"
    environment: str = "development"

    # --- Securite ---
    # Valeur de repli uniquement pour le developpement local / les tests.
    # En production, JWT_SECRET_KEY est obligatoire (verifie au demarrage).
    jwt_secret_key: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # --- Base de donnees ---
    database_url: str = f"sqlite:///{BASE_DIR / 'data' / 'airquality.db'}"

    # --- Comptes de demonstration crees au premier demarrage ---
    bootstrap_admin_username: str = "admin"
    bootstrap_admin_password: str = "Admin#2026"
    bootstrap_operator_username: str = "operateur"
    bootstrap_operator_password: str = "Opérateur#2026"
    seed_demo_data: bool = True

    # --- Limitation de debit (requetes / fenetre en secondes) ---
    rate_limit_sensor: int = 120
    rate_limit_sensor_window: int = 60
    rate_limit_api: int = 300
    rate_limit_api_window: int = 60
    rate_limit_login: int = 10
    rate_limit_login_window: int = 60

    # --- Regles de validation des mesures ---
    max_future_skew_minutes: int = 5
    max_past_age_days: int = 365
    max_batch_size: int = 500

    # --- Composant intelligent ---
    anomaly_contamination: float = 0.02
    anomaly_min_history: int = 30
    anomaly_zscore_threshold: float = 3.5
    model_dir: str = str(BASE_DIR / "data" / "models")

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.is_production and settings.jwt_secret_key.startswith("dev-only"):
        raise RuntimeError(
            "JWT_SECRET_KEY doit être defini via l'environnement en production."
        )
    return settings


settings = get_settings()
