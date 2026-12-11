# Sécurité et qualité

Mini-projet 13 · Groupe 5 — Hatim Tajimi, Saad Belekbira, Houssam El Moutaqui

---

## 1. Deux moyens d'authentification disjoints

Le sujet demande d'*« authentifier les capteurs par clé distincte »*. Ce n'est
pas un détail de forme : un capteur et un opérateur n'ont ni le même cycle de
vie, ni les mêmes droits, ni le même risque de compromission.

| | Capteur | Opérateur / administrateur |
|---|---|---|
| Moyen | clé d'API (`X-API-Key`) | mot de passe → jeton JWT |
| Durée | jusqu'à révocation | expiration (60 min par défaut) |
| Droits | écrire des mesures **sur sa seule station** | lire ; gérer selon le rôle |
| Stockage | empreinte SHA-256 | empreinte PBKDF2-HMAC-SHA256 |
| Révocation | immédiate, par clé | désactivation du compte |

Vérifications croisées, chacune couverte par un test :

- un jeton d'opérateur sur `POST /api/v1/mesures` → `401`
  (`test_jeton_utilisateur_ne_vaut_pas_cle_capteur`) ;
- une clé capteur sur un endpoint de lecture → `401` (la dépendance attend un
  jeton) ;
- une clé utilisée avec `station_code` d'une autre station → `403
  STATION_NON_AUTORISEE` (`test_cle_ne_peut_pas_ecrire_sur_une_autre_station`).

## 2. Secrets

**Aucun secret n'est présent dans le code source.** Toute la configuration
sensible passe par des variables d'environnement, lues par `pydantic-settings`
depuis un fichier `.env` qui n'est pas versionné.

| Fichier | Versionné | Contenu |
|---|---|---|
| `.env.example` | **oui** | noms des variables et valeurs d'exemple non secrètes |
| `.env` | **non** (`.gitignore`) | valeurs réelles |
| `data/cles_capteurs.json` | **non** (`.gitignore`) | clés de démonstration en clair |

Garde-fou au démarrage : si `ENVIRONMENT=production` et que `JWT_SECRET_KEY`
garde encore sa valeur de développement, l'application **refuse de démarrer**
(`backend/app/config.py`). Une mise en production avec une clé de signature
connue est donc impossible par inadvertance.

## 3. Mots de passe

```
PBKDF2-HMAC-SHA256 · 240 000 itérations · sel aléatoire de 16 octets par compte
format stocké : pbkdf2_sha256$240000$<sel hex>$<empreinte hex>
```

- Aucun mot de passe n'est stocké en clair, ni journalisé.
- Le sel est propre à chaque compte : deux comptes de même mot de passe ont des
  empreintes différentes (`test_deux_empreintes_du_meme_mot_de_passe_sont_distinctes`).
- La comparaison utilise `hmac.compare_digest`, à temps constant.
- **Choix technique** : `passlib`, souvent utilisé pour cela, dépend du module
  `crypt` retiré de la bibliothèque standard en Python 3.13. Nous utilisons
  directement `hashlib.pbkdf2_hmac`, qui est dans la bibliothèque standard, sans
  dépendance supplémentaire.

## 4. Clés capteur

```
Format émis : aqs_<code-station-en-minuscules>_<secret urlsafe de 32 octets>
Stocké      : SHA-256 de la clé complète (unique en base)
Identifiant public : 12 premiers caractères de l'EMPREINTE, pas de la clé
```

Trois propriétés :

1. **La clé en clair n'existe nulle part en base.** La recherche se fait en
   hachant la clé présentée puis en comparant les empreintes.
2. **Aucun fragment du secret n'est persisté.** L'identifiant public est dérivé
   de l'empreinte. C'est une correction apportée après que
   `test_journal_ne_contient_aucun_secret` a révélé qu'une tranche de la clé
   apparaissait dans le journal (voir `docs/rapport-tests.md` § 4.3).
3. **La valeur en clair n'est retournée qu'une fois**, à la création. Le listing
   des clés ne la contient pas (`test_cle_affichee_une_seule_fois`).

Révocation : `DELETE /api/v1/stations/{code}/cles/{id}`. Les envois suivants
reçoivent `403 API_KEY_REVOQUEE`. Une seconde révocation renvoie `409`.

## 5. Autorisations

Deux rôles, vérifiés **côté serveur** sur chaque opération protégée par une
dépendance FastAPI — jamais dans l'interface seule.

| Opération | Opérateur | Administrateur |
|---|---|---|
| Lire stations, mesures, alertes, agrégats, prévisions | ✅ | ✅ |
| Acquitter / clôturer une alerte | ✅ | ✅ |
| Créer ou modifier une station | ❌ `403` | ✅ |
| Émettre ou révoquer une clé capteur | ❌ `403` | ✅ |
| Créer ou lister des comptes | ❌ `403` | ✅ |
| Réentraîner le détecteur | ❌ `403` | ✅ |
| Consulter le journal | ❌ `403` | ✅ |

L'interface affiche en plus un message explicite plutôt qu'une page vide quand
un opérateur ouvre la page Administration : la garde visuelle double la garde
serveur, elle ne la remplace pas.

## 6. Validation des entrées

Deux niveaux volontairement redondants.

**Niveau 1 — contrat d'API (Pydantic)** : types, bornes plausibles par
indicateur, cohérence de l'horodatage, longueur des chaînes, taille des lots, et
`extra="forbid"` qui refuse tout champ non prévu.

**Niveau 2 — service métier** : nouveau contrôle des plages, existence et état
de la station, doublon.

Cette redondance est assumée : le niveau 1 protège le contrat HTTP, le niveau 2
protège le service, qui est aussi appelé directement par le script d'amorçage
sans passer par HTTP.

| Règle | Valeur | Dépassement |
|---|---|---|
| Horodatage dans le futur | tolérance 5 min | `422` |
| Horodatage dans le passé | 365 jours | `422` |
| Taille d'un lot | 500 mesures | `422` |
| Longueur d'un commentaire d'alerte | 1000 caractères | `422` |
| Longueur d'une clé présentée | 256 caractères | `401` |
| Au moins un polluant par mesure | — | `422` |

## 7. Limitation de débit

Fenêtre glissante en mémoire, protégée par un verrou, avec trois compteurs
indépendants :

| Cible | Défaut | Clé de comptage |
|---|---|---|
| Capteur | 120 requêtes / 60 s | identifiant public de la clé |
| API de lecture | 300 requêtes / 60 s | adresse IP du client |
| Connexion | 10 tentatives / 60 s | adresse IP du client |

La réponse `429` indique le délai d'attente dans
`error.details[0].retry_after_secondes`. La limite sur la connexion est une
protection contre l'essai systématique de mots de passe.

**Limite connue** : les compteurs sont en mémoire du processus. Correct pour un
prototype mono-processus ; un déploiement à plusieurs instances exigerait Redis
ou une passerelle d'API.

## 8. Journalisation

Sont tracés : connexions réussies et échouées, création de comptes, création et
modification de stations, émission et révocation de clés, ingestion de mesures
et de lots, réentraînement du modèle.

**Rien de sensible n'est écrit.** Avant insertion, le champ de détail est
inspecté : s'il contient l'un des mots `password`, `secret`, `token`,
`authorization`, `api_key` ou `cle`, il est remplacé par
`[detail masque : contenu potentiellement sensible]`. Un capteur est désigné par
`capteur:<identifiant public>`, jamais par sa clé.

Le journal est accessible au seul administrateur
(`test_operateur_ne_peut_pas_consulter_le_journal`).

## 9. Messages d'erreur

| Principe | Mise en œuvre |
|---|---|
| Ne pas révéler l'existence d'un compte | mot de passe incorrect et compte inexistant renvoient le même `401 IDENTIFIANTS_INVALIDES` |
| Ne pas révéler la politique de mot de passe | aucune contrainte de longueur à la connexion (voir `rapport-tests.md` § 4.2) |
| Ne pas exposer l'interne | une exception non prévue devient `500 INTERNAL_ERROR` sans trace ni détail technique |
| Rester exploitable | chaque erreur porte un code applicatif stable et un message en clair ; les erreurs de validation listent le champ fautif |

## 10. Données personnelles

Le sujet interdit les données réelles pour les démonstrations. Conformité :

- toutes les mesures sont produites par `data/simulator.py` ;
- les coordonnées des stations sont des points publics de Rabat et Témara,
  rattachés à des stations fictives ;
- aucune donnée personnelle n'est collectée : le modèle ne contient ni personne,
  ni adresse, ni identifiant individuel ;
- les comptes de démonstration portent des noms de fonction (`admin`,
  `operateur`), pas des noms de personnes.

**Conservation** : la base de démonstration est recréée à volonté par
`python -m scripts.seed_demo --reinitialiser`, qui supprime puis recrée toutes
les tables. Aucune purge automatique n'est implémentée : pour un déploiement
réel, il faudrait définir une durée de conservation des mesures et du journal,
et la documenter.

## 11. Ce qui manquerait pour une mise en service réelle

Dit franchement : ce prototype applique les exigences de sécurité du sujet, pas
celles d'un système en production.

1. **HTTPS obligatoire.** Les clés et jetons circulent en clair sur HTTP local.
2. **Rotation des clés capteur** et expiration automatique.
3. **Jetons de rafraîchissement** et révocation de jetons JWT : actuellement un
   jeton volé reste valable jusqu'à son expiration.
4. **Quotas distribués** (Redis) au lieu des compteurs en mémoire.
5. **Politique de mot de passe** plus stricte à la création (complexité,
   vérification contre les mots de passe compromis).
6. **Journal inviolable** : le journal est dans la même base que les données
   qu'il protège.
7. **Audit des dépendances** en continu, et versions figées (déjà fait dans
   `requirements.txt`).
