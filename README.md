# Traçabilité cacao : conformité des registres OCEAN / RA / Fairtrade

Application Streamlit pour contrôler et préparer les registres de producteurs de cacao d'une coopérative :

- suivi des livraisons au regard du registre ;
- conformité du registre OCEAN aux référentiels Rainforest Alliance (RA) et Fairtrade (FT) ;
- production d'un nouveau registre au format de référence.

Les fichiers sources ne sont jamais modifiés : chaque traitement produit une copie.

## Pages

| Page | Rôle |
|---|---|
| **Accueil** | Fichiers chargés (nom, nombre de lignes), synthèse calculée (planteurs conformes, codes à vérifier, livreurs hors registre, livré vs estimation), parcours en trois étapes et repères. |
| **1. Référentiels RA / FT** | |
| **Registre RA (GMR)** / **Registre Fairtrade** | Affichent les onglets d'origine sans modification, et permettent de les exporter. |
| **2. Registre OCEAN** | |
| **Conformité RA / FT** | Vérifie si les codes planteurs et plantations du registre OCEAN sont dans les référentiels RA et FT : absents, doublons, codes suspects, nombre d'unités par planteur. Exporte le rapport, les planteurs absents du RA et du FT, et le nouveau registre sans les planteurs retirés. |
| **Rattacher les parcelles** | Repère les parcelles de « Per farm » rangées sous un autre planteur que celui de leur code plantation. Le RA sert de preuve : une parcelle est rattachée au planteur de son code si sa superficie et ses coordonnées concordent avec une unité de ce planteur dans le RA, et pas avec le planteur actuel ; sinon elle est à vérifier. Exporte le registre rattaché (totaux de « Per farmer » recalculés) et la liste à vérifier. À faire avant de retirer les producteurs sans parcelle. |
| **Producteurs sans parcelle** | Liste les producteurs de « Per farmer » qui n'ont aucune parcelle dans « Per farm » du même registre, et les parcelles de « Per farm » dont le producteur n'est pas dans « Per farmer ». On coche ceux à retirer et on télécharge une copie du registre sans eux ; le fichier chargé n'est pas modifié. |
| **Compléter le registre** | Ajoute au registre les colonnes de `REFERENCE_REGISTRE_OCEAN.xlsx` qui lui manquent, et les remplit. Une option remplace Aire, Rendement et Estimation de « Per farm » par les valeurs FT, sinon RA. Exporte le registre enrichi ou un nouveau registre au format de la référence. |
| **Registre** | Consultation du registre, filtres et contrôles de saisie. |
| **3. Livraisons** | |
| **Livraisons** | Consultation des lignes de livraison, filtres, contrôles de saisie et synthèses (par lot, par jour, par fichier). |
| **Contrôle registre** | Vérifie si les producteurs qui ont livré sont dans le registre OCEAN, ou au choix dans le registre RA seul (annexe S13 : membres de l'onglet 1, codes écrits autrement rapprochés). Liste les livreurs hors registre (avec le code suggéré), les planteurs du registre sans livraison et le bilan par lot. |
| **SUIVI TRACA 25-26** | Reproduit la feuille de suivi : une ligne par planteur, un bloc par chargement. |

## Installation et lancement

Prérequis : Python 3.12.

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt     # Windows
.venv\Scripts\streamlit run app.py
```

Sous Windows, `Lancer_streamlit.bat` fait tout cela : il crée l'environnement au premier lancement, puis démarre l'application. `Lancer_remplissage.bat` ouvre l'outil de remplissage en Tkinter.

## Données

**Aucune donnée n'est versionnée.** Les registres, les livraisons et les exports contiennent des données personnelles de producteurs : ils sont exclus par `.gitignore`.

En local, l'application cherche les fichiers dans le dossier du projet, dans le dossier Téléchargements et dans le dossier indiqué par la variable d'environnement `TRACA_DOSSIER`. On peut aussi les importer depuis chaque page. Les fichiers chargés restent disponibles sur toutes les pages jusqu'à la fermeture de l'onglet.

Variables d'environnement (facultatives) :

| Variable | Effet |
|---|---|
| `TRACA_DOSSIER` | Dossier supplémentaire où chercher les classeurs (en local). |
| `TRACA_FICHIERS_POSTE` | `0` : désactive la recherche de fichiers sur le poste ; `1` : la force. Par défaut, elle est active en local et désactivée sur Streamlit Community Cloud. |
| `TRACA_CAMPAGNE` | Campagne affichée en bas du menu (ex. `2026-2027`). Par défaut, elle est déduite de la date, la campagne commençant en octobre. |

| Fichier attendu | Onglets utilisés |
|---|---|
| Registre OCEAN (`CI_*.xlsx`) | `Per farm`, `Per farmer` |
| Référentiel RA (`Registre_RA*.xlsx`) | `1. l'exploitation agricole`, `2. Produit agricole certifié`, `3. Unité agricole` |
| Référentiel Fairtrade (`*Fairtrade*.xlsx`) | `Producteurs`, `Plantations` |
| Référence du registre (`REFERENCE*REGISTRE*.xlsx`) | `Per farm`, `Per farmer` (en-têtes seulement) |

Le registre OCEAN peut avoir ses en-têtes en français ou en anglais : « Code Plantation » ou « Farm Code », « Aire (Ha) » ou « Area (Ha) », « #plantations » ou « #farms », etc. Les équivalences sont dans `traca/domaine/entetes.py`. Dans le RA, « 4. Superficie… » peut aussi s'écrire « 4, Superficie… ».

## Règles principales

**Conformité**
- Le RA et le FT sont facultatifs : un seul suffit. Les vérifications d'un référentiel non chargé sont sautées, et on peut choisir « Ne pas utiliser » dans la liste des fichiers.
- Avant comparaison, les codes sont nettoyés : espaces de début et de fin retirés, casse ignorée.
- Un code retrouvé seulement à un format près (tirets, zéros de tête, espaces internes, accents : « SOL-TAÏ-0002 P1 » pour « SOL-TAI-0002-P1 ») **compte comme trouvé**, mais il est signalé « à vérifier ».
- Plantations : « P1-X » et « P-X » (par exemple OCEAN « P1-UPAS-BI-003 », RA « P-UPAS-BI-003 ») sont aussi trouvés à un format près, **seulement si le planteur n'a qu'une plantation de chaque côté**. Les données ne sont pas corrigées.
- Plantations : « X _P1 » (ou « X _ ») d'OCEAN est trouvé à un format près quand le référentiel écrit le code du planteur seul, « X », pour son unique unité (ex. RA SCANCCB : « AT_0002 » pour « AT_0002 _P1 »), **seulement si le planteur X n'a qu'une plantation de chaque côté**. Côté OCEAN, X se lit dans le code plantation.
- Taux de conformité = codes trouvés (exactement ou à un format près) ÷ codes OCEAN distincts.
- Exports : rapport de conformité, anomalies (un onglet par type, « À vérifier » en premier), planteurs absents, fichier propre.

**Fichier propre** (registre OCEAN réduit à ce qui est dans le référentiel)
- On retire les planteurs absents de tous les référentiels contrôlés (RA et FT, ou le seul chargé), avec leurs plantations.
- On retire les plantations absentes de tous les référentiels contrôlés.
- On retire enfin les planteurs restés sans plantation : chaque planteur gardé a au moins une plantation.
- Les codes trouvés à un format près sont gardés. Formules, filtres, mises en forme conditionnelles et noms définis sont recalés comme lors d'une suppression de lignes dans Excel.

**Complétion selon la référence**
- Colonne présente dans le registre, en français ou en anglais : elle est laissée telle quelle. Colonne absente : elle est ajoutée et remplie. Colonne présente mais entièrement vide : elle est remplie sur place.
- Valeurs prises dans les référentiels (Aire, Rendement, Estimation de « Per farm ») : FT, sinon RA. Le RA ne donne la superficie et l'estimation que par planteur. Pour un planteur qui a plusieurs plantations, l'aire vient de l'unité agricole du RA (onglet 3), et l'estimation du planteur est répartie au prorata des superficies de ses unités.
- Quand l'Aire de « Per farm » est remplacée, « Total area » de « Per farmer » est recalculée : somme des aires de ses plantations.
- Un code écrit à un format près dans le référentiel (« SOL-DJI-0002 P1 » pour « SOL-DJI-0002-P1 ») est retrouvé, s'il est le seul dans ce cas.
- Remplissage de « Per farmer » à partir de ses plantations dans « Per farm » :
  - surface et estimation : sommes ;
  - rendement (kg/ha) : somme des estimations ÷ somme des aires de ses plantations (moyenne pondérée par la surface) ;
  - nombre de plantations : comptage ;
  - genre, section, entrepôt, coopérative, pays, type : valeur dominante par surface.
- Certification :
  - « RA » si toutes les plantations du planteur sont « RA » ;
  - sinon « FT/RA », « FT » ou « RA » selon sa présence dans les référentiels.

Les règles détaillées sont décrites en tête des modules `traca/domaine/conformite.py` et `traca/domaine/completion.py`.

### Livraisons

- Sources : fichiers de livraison (un par lot, ou un fichier compilé ; toutes les feuilles dont l'en-tête, dans les 10 premières lignes, a un code planteur ou plantation, un poids, et un lot ou une date). Un fichier illisible, un registre ou un export de l'application est écarté et signalé, sans bloquer les autres.
- Registre : registre OCEAN (onglet « Per farmer », en-têtes français ou anglais) ou son fichier propre. Le registre déjà chargé sur la page Conformité ou Compléter peut être repris directement. Si l'onglet par planteur n'a pas de surfaces, elles viennent de l'onglet par plantation.
- Dates : date Excel, numéro de série Excel, texte jj/mm/aaaa ou aaaa-mm-jj. Poids : « 1 234,5 » accepté ; un poids illisible est signalé (« Poids illisible »).
- Codes : un code numérique garde son écriture (123, pas 123.0). Farmer_ID vide : déduit du code plantation (« YEYAFT 0451-P1 » → YEYAFT 0451). Un code écrit autrement qu'au registre est rapproché à un format près (espaces, tirets, zéros de tête), bloc par bloc : « ECA0008-1 » n'est pas rapproché d'ECA0081.
- Livraisons (toutes les pages) : si le registre chargé a un onglet « Per farm », le planteur d'une livraison est celui que « Per farm » donne pour son code plantation (Farm_ID) ; le Farmer_ID livré reste affiché (« CODE PLANTEUR LIVRAISON », contrôle « Corrigé par Per farm »).
- SUIVI TRACA : estimation = « Estimation » du registre (sinon surface × rendement moyen) ; « Alerte ≥ 70 % » à partir de 70 % livré, « Dépassement » au-delà de 100 % ; « Livré sans estimation » si le planteur livre sans estimation ; un Farm_ID vide n'est pas « incohérent ».
- Rapport de suivi (PDF, page SUIVI TRACA) : producteurs en dépassement (plus de 100 %), en alerte (70 % à 100 %) et hors registre ; une ligne par lot livré (n° de lot, date de livraison, volume du lot), avec le livré total, l'estimation et le % LIV.

## Déploiement sur Streamlit Community Cloud

1. Poussez le code sur GitHub (dépôt public ou privé). `.gitignore` exclut déjà les classeurs Excel et les données.
2. Sur [share.streamlit.io](https://share.streamlit.io), choisissez **Create app**, puis le dépôt, la branche `main` et le fichier principal `app.py`.
3. Dans **Advanced settings**, choisissez Python 3.12 (pandas 3 demande Python 3.11 ou plus). Vous pouvez y définir `TRACA_CAMPAGNE` dans les secrets, sous la forme `TRACA_CAMPAGNE = "2026-2027"`.
4. Cliquez sur **Deploy**. Les dépendances viennent de `requirements.txt` ; le thème et le dossier `static/` sont pris en compte automatiquement.

Sur le Cloud :

- **Les fichiers ne s'importent que par le bouton « Importer ».** Les options « Ou choisir un fichier trouvé sur le poste » et « dossier des fichiers de livraison sur le poste » n'existent qu'en local : elles sont masquées automatiquement.
- **Les fichiers importés restent dans la session du navigateur.** Ils sont lus par le serveur de l'application et ne sont envoyés à aucun autre service.
- **Les saisies du SUIVI TRACA (sacs, N° BA) restent dans la session de chaque utilisateur** : aucun fichier commun n'est lu ni écrit sur le serveur (partagé par tous et effacé à chaque redémarrage). Pour les conserver, téléchargez la feuille SUIVI TRACA (Excel), puis reprenez-la la fois suivante avec « Reprendre les saisies d'une feuille SUIVI TRACA exportée » (page SUIVI TRACA). En local, elles restent enregistrées dans `saisies_suivi_traca.json`.
- **Le dépôt est public, l'application l'est aussi.** Restreignez l'accès dans les réglages de partage de l'application si les registres ne doivent pas être visibles par d'autres personnes.

## Architecture

```
app.py                      navigation Streamlit
traca/
  domaine/                  règles métier pures (sans Excel ni Streamlit)
  application/              cas d'usage : orchestrent domaine et infrastructure
  infrastructure/           lecture et écriture Excel, fichiers du poste
    excel/                  modifications au niveau du XML (suppression de lignes, ajout de
                            colonnes, remplacement de cellules) : le reste du classeur est
                            recopié octet pour octet
  presentation/
    streamlit/              pages et composants : ui.py (cartes, indicateurs, filtres), calculs.py
                            (calculs en cache partagés), format.py (nombres et dates à la française),
                            habillage.py (CSS de la charte)
    tkinter/                outil de remplissage
tests/                      tests unitaires et d'intégration
```

Le contrôle de conformité peut aussi se lancer en ligne de commande :

```bash
python -m traca.application.conformite [OCEAN.xlsx RA.xlsx FT.xlsx [sortie.xlsx]]
```

## Tests

```bash
.venv\Scripts\python -m unittest discover -s tests
```

Les tests d'intégration qui ont besoin de fichiers réels (classeur OceanTrace, registres GMR ou Fairtrade) sont sautés quand ces fichiers sont absents du dossier du projet.
