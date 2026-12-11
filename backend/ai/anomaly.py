"""Composant intelligent : detection d'anomalies sur les mesures capteurs.

Deux methodes complementaires, volontairement simples et auditables :

1. `IsolationForest` (scikit-learn), entraine sur l'historique multivarie de
   la plateforme. Detecte les combinaisons inhabituelles (p. ex. PM2.5 eleve
   avec une humidite et une temperature atypiques) meme sans depassement de
   seuil.
2. Score z robuste (mediane / MAD) par station et par indicateur. Interpretable
   et utilisable des les premieres dizaines de mesures, quand le modele
   multivarie n'est pas encore fiable.

Le resultat n'est jamais presente comme une certitude : la reponse expose la
methode, le score, le niveau de confiance et les limites connues.
"""
from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime

import numpy as np

from backend.ai.thresholds import INDICATEURS

FEATURES: tuple[str, ...] = INDICATEURS


@dataclass
class ResultatAnomalie:
    est_anomalie: bool
    score: float
    methode: str
    confiance: str
    indicateurs_suspects: list[dict] = field(default_factory=list)
    limites: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _vecteur(mesure: dict) -> list[float | None]:
    return [mesure.get(cle) for cle in FEATURES]


def _mad_zscores(
    historique: list[dict], mesure: dict, seuil: float
) -> list[dict]:
    """Score z robuste par indicateur : 0.6745 * |x - mediane| / MAD."""
    suspects: list[dict] = []
    for cle in FEATURES:
        valeur = mesure.get(cle)
        if valeur is None:
            continue
        serie = np.array(
            [h[cle] for h in historique if h.get(cle) is not None], dtype=float
        )
        if serie.size < 10:
            continue
        mediane = float(np.median(serie))
        mad = float(np.median(np.abs(serie - mediane)))
        if mad < 1e-9:
            # Serie quasi constante : on retombe sur l'ecart-type.
            ecart = float(np.std(serie))
            if ecart < 1e-9:
                continue
            z = abs(float(valeur) - mediane) / ecart
        else:
            z = 0.6745 * abs(float(valeur) - mediane) / mad
        if z >= seuil:
            suspects.append(
                {
                    "indicateur": cle,
                    "valeur": round(float(valeur), 3),
                    "mediane_station": round(mediane, 3),
                    "score_z_robuste": round(z, 2),
                    "seuil_z": seuil,
                }
            )
    suspects.sort(key=lambda d: d["score_z_robuste"], reverse=True)
    return suspects


class DetecteurAnomalies:
    """Detecteur reentrainable, protege par un verrou (acces concurrent FastAPI)."""

    def __init__(self, contamination: float = 0.02, seuil_z: float = 3.5) -> None:
        self.contamination = contamination
        self.seuil_z = seuil_z
        self._lock = threading.Lock()
        self._model = None
        self._moyennes: np.ndarray | None = None
        self._ecarts: np.ndarray | None = None
        self.n_echantillons = 0
        self.entraine_le: datetime | None = None

    # ------------------------------------------------------------------ #
    @property
    def est_entraine(self) -> bool:
        return self._model is not None

    def entrainer(self, historique: list[dict]) -> dict:
        """Entraine IsolationForest sur l'historique fourni.

        Les valeurs manquantes sont remplacees par la moyenne de la colonne ;
        les colonnes entierement vides sont mises a zero.
        """
        from sklearn.ensemble import IsolationForest

        if len(historique) < 30:
            with self._lock:
                self._model = None
                self.n_echantillons = len(historique)
            return {
                "entraine": False,
                "raison": "historique insuffisant (< 30 mesures)",
                "n_echantillons": len(historique),
            }

        matrice = np.array(
            [[m.get(cle) if m.get(cle) is not None else np.nan for cle in FEATURES] for m in historique],
            dtype=float,
        )
        moyennes = np.nanmean(
            np.where(np.all(np.isnan(matrice), axis=0), 0.0, matrice), axis=0
        )
        moyennes = np.nan_to_num(moyennes, nan=0.0)
        matrice = np.where(np.isnan(matrice), moyennes, matrice)
        ecarts = matrice.std(axis=0)
        ecarts[ecarts < 1e-9] = 1.0
        normalisee = (matrice - moyennes) / ecarts

        modele = IsolationForest(
            n_estimators=200,
            contamination=self.contamination,
            random_state=42,
            n_jobs=1,
        )
        modele.fit(normalisee)

        with self._lock:
            self._model = modele
            self._moyennes = moyennes
            self._ecarts = ecarts
            self.n_echantillons = len(historique)
            self.entraine_le = datetime.now()

        return {
            "entraine": True,
            "n_echantillons": len(historique),
            "contamination": self.contamination,
            "features": list(FEATURES),
        }

    # ------------------------------------------------------------------ #
    def evaluer(self, mesure: dict, historique_station: list[dict]) -> ResultatAnomalie:
        suspects = _mad_zscores(historique_station, mesure, self.seuil_z)
        limites: list[str] = [
            "Les données de démonstration sont simulées : les scores ne sont pas transposables en conditions réelles.",
            "Une anomalie statistique signale un comportement inhabituel, pas nécessairement un risque sanitaire.",
        ]

        with self._lock:
            modele = self._model
            moyennes = self._moyennes
            ecarts = self._ecarts

        if modele is None or moyennes is None or ecarts is None:
            est_anomalie = bool(suspects)
            limites.append(
                "Modèle multivarié non disponible (historique insuffisant) : repli sur le score z robuste par indicateur."
            )
            return ResultatAnomalie(
                est_anomalie=est_anomalie,
                score=round(suspects[0]["score_z_robuste"], 3) if suspects else 0.0,
                methode="score_z_robuste_mad",
                confiance="faible" if est_anomalie else "indeterminee",
                indicateurs_suspects=suspects,
                limites=limites,
            )

        vecteur = np.array(
            [[v if v is not None else np.nan for v in _vecteur(mesure)]], dtype=float
        )
        vecteur = np.where(np.isnan(vecteur), moyennes, vecteur)
        normalise = (vecteur - moyennes) / ecarts

        score_decision = float(modele.decision_function(normalise)[0])
        prediction = int(modele.predict(normalise)[0])  # -1 = anomalie
        anomalie_modele = prediction == -1

        if len(historique_station) < 10:
            limites.append(
                "Historique de la station trop court (< 10 mesures) : le score z robuste n'est pas calculé."
            )

        est_anomalie = anomalie_modele or bool(suspects)
        if anomalie_modele and suspects:
            confiance = "elevee"
        elif anomalie_modele:
            confiance = "moyenne"
        elif suspects:
            confiance = "faible"
        else:
            confiance = "indeterminee"

        return ResultatAnomalie(
            est_anomalie=est_anomalie,
            # Score positif = plus anormal, pour une lecture directe.
            score=round(-score_decision, 4),
            methode="isolation_forest+score_z_robuste",
            confiance=confiance,
            indicateurs_suspects=suspects,
            limites=limites,
        )

    def info(self) -> dict:
        with self._lock:
            return {
                "methode": "IsolationForest (scikit-learn) + score z robuste (médiane/MAD)",
                "entraine": self._model is not None,
                "n_echantillons_entrainement": self.n_echantillons,
                "contamination": self.contamination,
                "seuil_z_robuste": self.seuil_z,
                "features": list(FEATURES),
                "entraine_le": self.entraine_le.isoformat() if self.entraine_le else None,
            }


detecteur = DetecteurAnomalies()
