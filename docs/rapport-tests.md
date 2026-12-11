# Rapport de tests

Mini-projet 13 · Groupe 5 — Hatim Tajimi, Saad Belekbira, Houssam El Moutaqui

```bash
pytest                                        # suite complète
pytest backend/tests/test_performance.py -s   # temps de réponse détaillés
```

---

## 1. Résultat global

```
112 passed in 37.64s
```

| Fichier | Cas | Ce qu'il couvre |
|---|---|---|
| `test_contrat_api.py` | 5 | enveloppe de réponse, sonde de santé, documentation OpenAPI, 404 structuré, référentiel de seuils |
| `test_securite.py` | 20 | hachage, JWT, rôles, clés capteur, révocation, quotas, journal sans secret |
| `test_mesures.py` | 25 | cas nominal, plages, horodatage, fuseaux, doublons, lots, pagination, filtres |
| `test_ia.py` | 20 | seuils / plages / anomalies, indice, détection sur données préparées, repli, prévision |
| `test_alertes.py` | 11 | déclenchement, regroupement, cycle de vie, transitions interdites, historique |
| `test_indicateurs.py` | 11 | agrégats exacts, périodes vides, prévision par l'API, état et réentraînement du modèle |
| `test_stations.py` | 16 | création, doublons, validation, filtres, clés, comptes |
| `test_performance.py` | 4 | temps de réponse moyen, médian, percentile 95 et maximum |

**Isolation** : les tests utilisent une base SQLite temporaire créée dans un
répertoire propre à l'exécution. Les variables d'environnement sont fixées dans
`conftest.py` **avant** l'import de l'application, puisque la configuration et
le moteur sont construits à l'import. La base de démonstration n'est jamais
touchée. Les compteurs de quota sont remis à zéro avant et après chaque test,
pour que l'ordre d'exécution n'ait pas d'influence.

## 2. Couverture du plan minimal exigé

Le sujet du mini-projet 13 fixe six exigences. Chacune est couverte.

| Exigence du sujet | Tests correspondants | Résultat |
|---|---|---|
| Mesure valide et mesure hors plage | `test_mesure_valide_est_enregistree_et_analysee`, `test_valeur_hors_plage_plausible_refusee` (6 cas paramétrés : humidité 142 % et −5 %, température 95 °C, PM2.5 −3, PM10 9999, CO 250) | ✅ |
| Horodatage invalide et doublon | `test_horodatage_dans_le_futur_refuse`, `test_horodatage_trop_ancien_refuse`, `test_horodatage_mal_forme_refuse`, `test_horodatage_avec_fuseau_est_normalise_en_utc`, `test_doublon_station_horodatage_refuse` | ✅ |
| Clé capteur invalide et quota dépassé | `test_mesure_refusee_sans_cle`, `test_cle_capteur_inconnue_refusee`, `test_cle_revoquee_refusee`, `test_cle_ne_peut_pas_ecrire_sur_une_autre_station`, `test_quota_capteur_depasse_retourne_429` | ✅ |
| Détection d'anomalie sur données préparées | `test_mesure_normale_non_signalee`, `test_valeur_extreme_signalee`, `test_profil_multivarie_incoherent_signale`, `test_repli_sans_entrainement_reste_fonctionnel` | ✅ |
| Acquittement d'alerte et historique | `test_acquittement_puis_cloture`, `test_cloture_directe_renseigne_l_acquittement`, `test_transition_interdite_sur_alerte_cloturee`, `test_filtres_et_historique_des_alertes` | ✅ |
| Agrégation par station et période | `test_agregation_par_station_et_periode`, `test_repartition_par_statut_coherente`, `test_periode_sans_donnee_retourne_des_agregats_vides` | ✅ |

### Couverture de l'annexe A.5 (exigences communes)

| Exigence | Où |
|---|---|
| Tests unitaires de la logique métier et du prétraitement | `test_ia.py` : plages, seuils, indice, scores, agrégation horaire de la prévision |
| Tests d'intégration des endpoints | tous les autres fichiers, via `TestClient` sur l'application réelle |
| Tests de validation (champs manquants, formats, valeurs limites) | `test_mesures.py`, `test_stations.py` |
| Tests de sécurité (jeton absent, invalide, rôle insuffisant, quota) | `test_securite.py` |
| Tests du service IA (exemples représentatifs, cas ambigus, entrée non exploitable) | `test_ia.py` : `test_entree_non_exploitable_ne_leve_pas_d_exception`, `test_historique_court_mentionne_comme_limite` |
| Tests de performance (moyenne et percentile 95) | `test_performance.py` |
| Tests de non-régression | la suite entière, rejouée à chaque modification ; les trois défauts de la section 4 ont chacun laissé un test derrière eux |

## 3. Mesures de performance

Machine de test : macOS, Python 3.14, SQLite sur disque local, serveur de test
en processus (`TestClient`). Les valeurs mesurent le traitement applicatif, sans
latence réseau.

| Opération | n | Moyenne | Médiane | **p95** | Maximum |
|---|---|---|---|---|---|
| `GET /api/v1/mesures` (50 lignes, filtré) | 30 | 12,1 ms | 10,9 ms | **20,7 ms** | 24,2 ms |
| `POST /api/v1/mesures` (ingestion + analyse IA) | 25 | 16,2 ms | 15,5 ms | **19,1 ms** | 24,7 ms |
| `GET /api/v1/indicateurs` (agrégats) | 15 | 21,3 ms | 15,5 ms | **20,4 ms** | 99,6 ms |
| `POST /api/v1/mesures/lot` (100 mesures) | 1 | 511 ms total | — | — | 5,1 ms / mesure |

Lecture : l'ingestion d'une mesure coûte environ 16 ms, dont l'essentiel est la
lecture de l'historique de la station et l'inférence du détecteur. Le maximum de
99,6 ms sur les agrégats correspond au premier appel, qui charge le plan de
requête ; la médiane de 15,5 ms est représentative.

Les budgets inscrits dans les tests (400 ms en lecture, 900 ms en ingestion,
1500 ms sur les agrégats) sont volontairement larges : ils détectent une
régression franche, pas une variation de quelques millisecondes liée à la
machine.

## 4. Défauts trouvés par les tests et corrigés

Les tests ont été écrits avec le code, pas après. Trois défauts réels ont été
trouvés à la première exécution complète, et chacun est désormais verrouillé par
un test.

### 4.1 Les agrégats ignoraient le filtre de station

`repartition_statuts()` ne prenait pas de paramètre de station. Le tableau de
bord affichait donc, pour une station donnée, un nombre de mesures correct mais
une répartition par statut calculée sur **tout le réseau** — la somme des
statuts ne correspondait pas au total.

*Révélé par* `test_repartition_par_statut_coherente`, qui vérifie
`somme(statuts) == nb_mesures`.
*Corrigé* en ajoutant le filtre `station_id` à la requête et en le propageant
depuis le service.

### 4.2 La connexion renvoyait 422 au lieu de 401

Le schéma de connexion imposait un mot de passe de 6 caractères minimum. Un
essai avec un mot de passe court recevait donc `422 VALIDATION_ERROR` au lieu de
`401 IDENTIFIANTS_INVALIDES` — ce qui renseignait un attaquant sur la politique
de mot de passe en place, et distinguait deux cas qui doivent être
indiscernables.

*Révélé par* `test_mauvais_mot_de_passe_retourne_401`.
*Corrigé* en retirant la contrainte de longueur à la **connexion** : la politique
de mot de passe ne s'applique qu'à la **création** d'un compte.

### 4.3 Un fragment de clé capteur était stocké en base

L'identifiant public d'une clé était une tranche des 12 premiers caractères de
la clé en clair (`aqs_sta-rbt-01…`). Ce préfixe apparaissait en base et dans le
journal : un fragment du secret était donc persisté, et une fuite de la base
aurait réduit l'espace de recherche.

*Révélé par* `test_journal_ne_contient_aucun_secret`, qui vérifie l'absence de
la chaîne `aqs_` dans le journal.
*Corrigé* : l'identifiant public est maintenant dérivé de l'**empreinte
SHA-256**, pas de la clé. La base ne contient plus aucun fragment du secret,
même partiel. `test_cle_capteur_stockee_hachee` vérifie en plus que la clé en
clair n'apparaît nulle part dans la table.

### 4.4 Deux défauts corrigés avant la première exécution

Trouvés en relisant le code, et conservés ici car ils expliquent deux choix
visibles dans l'implémentation :

- **Traitement en lot** : un `db.rollback()` par ligne en erreur annulait aussi
  les lignes déjà acceptées du même lot. Remplacé par un **point de sauvegarde**
  (`begin_nested()`) par ligne. Vérifié par
  `test_lot_mixte_accepte_les_lignes_valides_et_rapporte_les_erreurs`.
- **Regroupement des alertes** : la fenêtre d'une heure était calculée sur
  l'heure d'ingestion. Rejouer 14 jours d'historique en 90 secondes produisait
  donc 9 alertes au lieu de 31, toutes agglomérées. La fenêtre porte désormais
  sur l'horodatage de la **mesure**, c'est-à-dire le temps de l'événement.

## 5. Vérification de l'interface

Les tests `pytest` ne couvrent pas l'interface : elle a besoin d'une API en
fonctionnement. Elle est donc vérifiée par un script séparé, reproductible, qui
s'appuie sur `streamlit.testing.v1.AppTest` — l'exécuteur sans navigateur de
Streamlit, qui rend chaque page en mémoire et remonte les exceptions :

```bash
uvicorn backend.app.main:app --port 8000 &   # l'API doit répondre
python -m scripts.verifier_interface         # code de sortie 0 ou 1
```

Le script vérifie **9 combinaisons page/profil** puis **7 branches déclenchées
par un bouton**, et il est écrit pour ne rien modifier durablement : la clé de
démonstration qu'il consomme est contrôlée en fin de course et réémise si elle a
été révoquée, de sorte que deux exécutions consécutives donnent le même
résultat.

| Vérification | Résultat |
|---|---|
| Les 7 pages s'exécutent sans exception, connecté en administrateur | ✅ |
| La page d'accueil s'affiche sans session (garde d'accès) | ✅ |
| La page Administration refuse un compte opérateur avec un message explicite | ✅ |
| Prévision : clic sur « Calculer » → graphique rendu | ✅ |
| Capteur simulé : clic sur « Transmettre » → mesure envoyée, erreur 409 affichée proprement en cas de doublon | ✅ |
| Mesures : clic sur « Afficher la fiche » → fiche et analyse rendues | ✅ |
| Alertes : clic sur « Confirmer » → transition appliquée | ✅ |
| Administration : émission puis révocation d'une clé, réentraînement du modèle | ✅ |

Dernière exécution : `Toutes les verifications passent.`

## 6. Analyse statique et revue finale

Une relecture complète a suivi la mise au point fonctionnelle. Elle s'appuie sur
deux analyseurs — `pyflakes` et `ruff` (règles F, E9, B, RET) — exécutés sur
`backend/`, `frontend/`, `data/` et `scripts/`. Ces deux outils servent à la
revue et ne figurent pas dans `requirements.txt` : ils ne sont pas nécessaires
pour faire tourner le projet.

| Contrôle | Résultat |
|---|---|
| `pyflakes` sur tout le code | 0 signalement |
| `ruff` (F, E9, B, RET) | 0 signalement, hors deux idiomes assumés (`B008` pour `Depends()`, `C408` pour `dict()`) |
| Classes de schéma définies mais jamais utilisées | 0 (41 composants OpenAPI, tous atteignables) |
| Opérations OpenAPI sans schéma de réponse typé | 0 sur 26 |
| API Streamlit dépréciées (`use_container_width`) | 0 occurrence |
| `unsafe_allow_html` dans `frontend/` | 0 occurrence |
| Graphiques et tableaux sans nom accessible (`alt=`) | 0 sur 7 graphiques et 12 tableaux |
| Avertissements de dépréciation venant de notre code, pendant `pytest` | 0 (il en reste **un**, émis par `fastapi.testclient` lui-même au sujet de `httpx`) |
| Noms de tests cités dans la documentation et absents du code | 0 |

Ce qu'elle a corrigé, au-delà du cosmétique :

- **Du code mort qui annonçait une fonctionnalité inexistante.** Le contrôle
  `413 LOT_TROP_VOLUMINEUX` du lot de mesures était inatteignable : la validation
  Pydantic (`max_length`) refuse le lot en `422` avant lui. Le code a été
  supprimé et, surtout, les trois documents qui promettaient ce `413` ont été
  corrigés : une documentation qui décrit un comportement absent est un défaut.
- **Treize classes de schéma inutilisées.** Plutôt que de les supprimer, elles
  ont été câblées comme `response_model` sur chaque endpoint. Les réponses du
  contrat sont donc maintenant **typées dans OpenAPI**, ce que l'annexe A
  demande, au lieu d'être documentées en prose.
- **Un piège de configuration.** `DATABASE_URL` valait `sqlite:///./data/...`,
  un chemin relatif : lancer l'API depuis un autre dossier créait une base vide
  au lieu de signaler l'erreur. La ligne est désormais commentée, le défaut du
  code étant un chemin absolu.
- **Une dépréciation de Starlette** (`HTTP_422_UNPROCESSABLE_ENTITY`), traitée
  avec un repli sur le nouveau nom pour rester compatible des deux côtés.
- **Du HTML injecté dans l'interface**, remplacé par les composants natifs
  (`st.metric(border=True)`, `st.badge`), conformément à la consigne de
  Streamlit lui-même de ne pas styler une application en CSS brut.
- **Sept `zip()` sans `strict=True`.** Aucun ne tronquait réellement les
  données, les longueurs étant garanties par construction — mais le défaut
  serait silencieux, donc le contrôle est désormais explicite.

## 7. Vérification manuelle des codes d'erreur

Scénarios rejoués contre l'API en fonctionnement (`curl`) :

| Scénario | Code HTTP | Code applicatif |
|---|---|---|
| Mesure sans clé | 401 | `API_KEY_MANQUANTE` |
| Clé inconnue | 401 | `API_KEY_INVALIDE` |
| Humidité à 150 % | 422 | `VALIDATION_ERROR` |
| Horodatage dans le futur | 422 | `VALIDATION_ERROR` |
| Clé utilisée sur une autre station | 403 | `STATION_NON_AUTORISEE` |
| Mesure dupliquée | 409 | `MESURE_DUPLIQUEE` |
| Opérateur accédant au journal | 403 | `FORBIDDEN` |
| Station inexistante en recherche | 404 | `STATION_INCONNUE` |

## 8. Ce qui n'est pas couvert

Dit explicitement, pour que la lecture du rapport ne soit pas trompeuse :

- **Pas de test de charge.** Le sujet mentionne Locust comme outil possible ;
  nous mesurons des temps de réponse unitaires et un lot de 100 mesures, pas un
  comportement à plusieurs centaines de requêtes concurrentes.
- **Pas de test de concurrence réelle.** La contrainte `UNIQUE(station_id,
  horodatage)` protège des doublons en cas de course, mais nous ne l'avons pas
  éprouvée avec des requêtes simultanées.
- **Pas de mesure de couverture de code.** Le nombre de tests et la table de
  couverture fonctionnelle ci-dessus en tiennent lieu ; un taux de couverture
  aurait été plus facile à produire que à interpréter.
- **Pas de test du mode sombre de l'interface.** La palette des graphiques
  possède des valeurs validées pour le fond sombre, mais le thème par défaut est
  clair et c'est ce thème qui est testé.
