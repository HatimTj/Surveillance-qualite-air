# Rapport d'évaluation du composant intelligent

Mini-projet 13 · Groupe 5 — Hatim Tajimi, Saad Belekbira, Houssam El Moutaqui

Reproduire ce rapport, chiffre pour chiffre :
```bash
python -m scripts.evaluer_modele --jours 7
```

La fenêtre évaluée est **ancrée** au 1ᵉʳ décembre 2026 et non calée sur l'heure
courante. Le simulateur est graîné par station, mais la phase de ses cycles
horaire et hebdomadaire dépend de la date de fin : avec une fenêtre glissante,
les chiffres du modèle bougeraient d'un jour à l'autre et ce rapport
cesserait d'être vérifiable. `--fin maintenant` rejoue l'évaluation sur les
sept derniers jours, au prix de cette reproductibilité.

---

## 1. Les trois notions à ne pas confondre

Le cahier des charges demande explicitement de *« définir les plages plausibles
et distinguer seuil métier et anomalie statistique »*. C'est la décision de
conception la plus importante du projet, et elle se lit directement dans le code
(`backend/ai/thresholds.py` pour les deux premières, `backend/ai/anomaly.py`
pour la troisième).

| | Plage plausible | Seuil métier | Anomalie statistique |
|---|---|---|---|
| **Question posée** | cette valeur est-elle physiquement possible ? | la valeur dépasse-t-elle une norme sanitaire ? | cette valeur est-elle inhabituelle **ici** ? |
| **Nature du résultat** | fait | fait | **estimation** |
| **Source** | physique du capteur | OMS 2021 / bandes EAQI | modèle appris sur l'historique |
| **Si oui** | mesure **refusée** (`422`) | mesure acceptée, alerte de type `seuil` | mesure acceptée, alerte de type `anomalie` |
| **Certitude** | totale | totale | **aucune** — score, confiance et limites exposés |

Conséquence concrète : une valeur de 82 µg/m³ de PM2.5 est une donnée **valide**
qui dépasse un seuil. Une humidité de 150 % est une donnée **invalide**. Et une
valeur de 28 µg/m³ peut être anormale sur une station de banlieue sans dépasser
aucun seuil.

## 2. Détection d'anomalies : deux méthodes complémentaires

### 2.1 `IsolationForest` (multivarié)

| Paramètre | Valeur | Justification |
|---|---|---|
| Bibliothèque | scikit-learn | demandée par le sujet, implémentation éprouvée |
| Arbres | 200 | stabilise le score sans coût sensible à ce volume |
| Contamination | 2 % | taux d'anomalies attendu ; règle le seuil de décision |
| Variables | 7 (température, humidité, PM2.5, PM10, NO₂, O₃, CO) | toutes les grandeurs collectées |
| Prétraitement | centrage/réduction, valeurs manquantes remplacées par la moyenne de la colonne | les variables ont des ordres de grandeur très différents (0,5 mg/m³ pour le CO, 50 µg/m³ pour l'ozone) |
| Graine | 42 | résultats reproductibles |

Ce que cette méthode apporte : elle détecte les **combinaisons** improbables.
Une température de 1 °C avec 99 % d'humidité et un ozone quasi nul est un
triplet que chaque valeur prise isolément ne trahit pas, mais qui n'apparaît
jamais dans l'historique.

### 2.2 Score z robuste médiane / MAD (par indicateur et par station)

```
z = 0,6745 × |x − médiane| / MAD        seuil : z ≥ 3,5
```

La médiane et l'écart absolu médian sont insensibles aux valeurs extrêmes, à la
différence de la moyenne et de l'écart-type : un historique qui contient déjà
des pics ne fait pas dériver la référence. Quand la série est quasi constante
(MAD ≈ 0), on retombe sur l'écart-type pour éviter une division par zéro.

Cette méthode apporte deux choses :
- elle **nomme** l'indicateur fautif, ce que `IsolationForest` ne fait pas — la
  réponse d'API liste les indicateurs suspects avec leur score ;
- elle fonctionne dès une dizaine de mesures, et sert donc de **repli** quand le
  modèle multivarié n'est pas encore entraîné (service dégradé, jamais en
  erreur).

### 2.3 Niveau de confiance

| Modèle multivarié | Score z | Confiance annoncée |
|---|---|---|
| anomalie | ≥ 1 indicateur suspect | `elevee` |
| anomalie | aucun | `moyenne` |
| normal | ≥ 1 indicateur suspect | `faible` |
| normal | aucun | `indeterminee` (pas d'anomalie) |

Une confiance `elevee` reste une estimation. L'API et l'interface affichent
systématiquement les limites à côté du résultat.

## 3. Protocole d'évaluation

Le générateur de mesures (`data/simulator.py`) injecte des événements dont la
nature est **connue** : la colonne `evenement_injecte` fournit donc une vérité
terrain, ce qui permet de mesurer les performances au lieu de les affirmer.

| Événement injecté | Ce qu'il simule | Ce qu'un seuil devrait voir | Ce qu'un modèle devrait voir |
|---|---|---|---|
| `pic` | épisode de pollution de plusieurs heures (montée puis retour) | oui, si l'amplitude dépasse le seuil | oui |
| `panne` | capteur bloqué sur une valeur aberrante (humidité à 99,9 %, PM2.5 à 0,5) | **non** : les valeurs restent sous les seuils | oui |
| `inversion` | profil température/humidité incohérent | **non** : aucun polluant concerné | oui |

Protocole :
1. entraînement sur 672 mesures générées **sans** événement (comportement normal) ;
2. évaluation sur 672 mesures générées **avec** événements, 4 stations, pas horaire ;
3. rejeu **chronologique** : chaque mesure est évaluée avec le seul historique
   qui la précède, jamais avec le futur. C'est exactement le chemin de code
   suivi lors d'une ingestion réelle.

Prévalence : 24 mesures sous événement sur 672, soit **3,57 %**.

## 4. Résultats

| Mécanisme | VP | FP | FN | VN | Précision | Rappel | F1 | Taux de faux positifs |
|---|---|---|---|---|---|---|---|---|
| Règle de seuil métier | 13 | 0 | 11 | 648 | **1,000** | 0,542 | 0,703 | 0,000 |
| Modèle d'anomalie | 23 | 24 | 1 | 624 | 0,489 | **0,958** | 0,648 | 0,037 |
| Union (ce que voit l'opérateur) | 23 | 24 | 1 | 624 | 0,489 | 0,958 | 0,648 | 0,037 |

### Matrice de confusion du modèle d'anomalie

```
                        prédit normal   prédit anormal
  réellement normal          624              24
  réellement anormal           1              23
```

### Rappel par type d'événement

| Type | Occurrences | Modèle | Règle de seuil | Union |
|---|---|---|---|---|
| `inversion` | 4 | **1,000** | 0,000 | 1,000 |
| `panne` | 5 | **1,000** | 0,000 | 1,000 |
| `pic` | 15 | 0,933 | 0,867 | 0,933 |

## 5. Lecture des résultats

**Les deux mécanismes sont complémentaires, et c'est le résultat le plus
important de cette évaluation.**

- **La règle est précise mais aveugle.** Précision de 1,000 : quand elle alerte,
  elle a raison — c'est normal, elle ne fait que comparer une valeur à un
  nombre, et un dépassement de seuil est un constat, pas une estimation. Mais
  son rappel est de 0,542, et surtout il tombe à
  **0,000** sur les pannes et les inversions : ces défauts ne dépassent aucun
  seuil sanitaire. Une plateforme qui ne reposerait que sur des seuils laisserait
  passer un capteur en panne pendant des heures.

- **Le modèle est sensible mais bruyant.** Rappel de 0,958, et 1,000 sur les
  pannes et les inversions : il voit précisément ce que la règle ne peut pas
  voir. En revanche sa précision est de 0,489 : environ une alerte d'anomalie
  sur deux est une fausse alerte. C'est la conséquence directe du réglage
  `contamination = 0,02`, qui autorise le modèle à signaler ~2 % des mesures, et
  du fait que les premières mesures de chaque station sont évaluées avec un
  historique très court.

- **L'union n'améliore pas le rappel** ici, parce que le modèle détecte déjà
  tous les cas vus par la règle. Les deux mécanismes restent néanmoins séparés
  dans l'application, car ils ne disent pas la même chose à l'opérateur : une
  alerte `seuil` est un constat, une alerte `anomalie` est une demande de
  vérification.

**Le seul faux négatif** est une mesure située au tout début d'un pic, là où
l'amplitude est encore faible (le profil d'intensité est sinusoïdal). C'est le
cas le moins grave à manquer : l'épisode est détecté sur ses heures centrales.

### Conséquences assumées dans le produit

| Constat | Décision |
|---|---|
| Le modèle produit ~4 % de faux positifs, soit une alerte d'anomalie sur deux | une alerte d'anomalie est de sévérité `information` ou `alerte`, jamais `critique` ; son message demande explicitement une vérification humaine |
| La règle ne voit pas les pannes | les deux mécanismes sont conservés, et le type d'alerte est visible partout |
| Un dépassement de niveau *information* est fréquent (seuil OMS PM2.5 à 15 µg/m³) | il est consigné dans la mesure mais n'ouvre **pas** d'alerte, pour ne pas noyer l'opérateur |
| Un épisode dure plusieurs heures | les alertes de même nature sont regroupées sur une fenêtre d'une heure, avec un compteur d'occurrences |

## 6. Indice de qualité de l'air

Version simplifiée de l'indice européen EAQI : un sous-indice de 1 à 6 par
polluant selon ses bandes, puis **le plus dégradé** des sous-indices disponibles.
L'échelle d'affichage (25, 50, 75, 100, 150, 200) et la classe (`bon`, `moyen`,
`degrade`, `mauvais`, `tres mauvais`, `extremement mauvais`) sont retournées
avec le polluant dominant.

**Limite assumée** : l'EAQI officiel s'appuie sur des moyennes horaires ou
journalières ; ici le calcul porte sur une mesure instantanée. L'indice sert à
comparer des stations entre elles, pas à produire une communication
réglementaire.

## 7. Prévision à court terme

| Élément | Choix |
|---|---|
| Modèle | régression ridge (α = 1,0) |
| Variables | retards 1, 2, 3 et 24 h ; moyenne glissante sur 6 h ; sinus et cosinus de l'heure |
| Pas | horaire, avec agrégation et interpolation des trous courts |
| Évaluation | **séparation chronologique** : les 20 % les plus récents forment le jeu de test |
| Repli | si moins de 72 points horaires : tendance linéaire + profil horaire moyen, signalé comme tel |
| Bornes | les prévisions sont ramenées dans la plage plausible de l'indicateur |

La séparation chronologique n'est pas un détail. Un découpage aléatoire
entraînerait le modèle sur des heures postérieures à celles qu'il doit prédire :
les métriques seraient excellentes et sans aucune valeur.

Résultats mesurés sur le jeu de démonstration (PM2.5, station `STA-RBT-01`,
63 points de test) :

| Métrique | Valeur |
|---|---|
| MAE | 3,58 µg/m³ |
| RMSE | 4,40 µg/m³ |
| MAPE | 17,7 % |

Contrairement aux chiffres du §4, ceux-ci portent sur la base de démonstration
en place, dont la fenêtre suit la date du jour : réamorcer la base les fait
varier de quelques dixièmes. Ils donnent un ordre de grandeur, pas une valeur
de référence.

**Limites** : la prévision est récursive, donc l'erreur s'accumule avec
l'horizon ; aucune variable exogène (météo prévue, trafic, événements) n'est
utilisée ; et les données d'apprentissage sont simulées, ce qui rend ces
chiffres non transposables à un déploiement réel.

## 8. Limites générales et pistes

**Limites**
1. Les données sont simulées. Le modèle apprend donc la structure du générateur,
   pas celle de l'atmosphère de Rabat.
2. Un seul modèle global pour toutes les stations, alors que leurs niveaux de
   fond diffèrent nettement. Le score z robuste par station compense en partie.
3. `contamination = 0,02` est un postulat, pas une mesure.
4. Aucun suivi de la dérive des données : le réentraînement est manuel.
5. Les 7 variables sont traitées sans décalage temporel ; le modèle multivarié
   ignore donc la dynamique.

**Pistes**
1. Un modèle par station, ou un modèle avec l'identifiant de station en variable.
2. Ajouter des variables de retard au détecteur, pour capter les ruptures de
   pente et pas seulement les niveaux inhabituels.
3. Calibrer `contamination` sur un jeu étiqueté par les opérateurs, en acceptant
   explicitement un compromis précision/rappel.
4. Comparer à une méthode saisonnière (résidus d'une décomposition horaire) pour
   réduire les faux positifs aux heures de pointe.
5. Boucler la boucle : enregistrer les alertes confirmées ou infirmées par les
   opérateurs et s'en servir comme jeu d'évaluation réel.
