# Traçabilité cacao : conformité des registres OCEAN / RA / Fairtrade

Application Streamlit pour contrôler et préparer les registres de producteurs de cacao d'une coopérative :

- suivi des livraisons au regard du registre ;
- conformité du registre OCEAN aux référentiels Rainforest Alliance (RA) et Fairtrade (FT) ;
- production d'un nouveau registre au format de référence.

Les fichiers sources ne sont jamais modifiés : chaque traitement produit une copie.

## Pages

| Page | Rôle |
|---|---|
| **Suivi des livraisons** | Compare les livraisons (lots d'export) au registre : taux de livraison, dépassements, hors registre, anomalies. |
| **Contrôle registre** | Vérifie si les producteurs qui ont livré sont dans le registre. Liste les livreurs hors registre (avec le code suggéré), les planteurs du registre sans livraison et le bilan par lot. |
| **Conformité RA / FT** | Vérifie si les codes planteurs et plantations du registre OCEAN sont dans les référentiels RA et FT : absents, doublons, codes suspects, nombre d'unités par planteur. Exporte le rapport, les planteurs absents du RA et du FT, et le nouveau registre sans les planteurs retirés. |
| **Compléter le registre** | Ajoute au registre les colonnes de `REFERENCE_REGISTRE_OCEAN.xlsx` qui lui manquent, et les remplit. Une option remplace Aire, Rendement et Estimation de « Per farm » par les valeurs FT, sinon RA. Exporte le registre enrichi ou un nouveau registre au format de la référence. |
| **SUIVI TRACA 25-26** | Reproduit la feuille de suivi : une ligne par planteur, un bloc par chargement. |
| **Registre** / **Livraisons** | Consultation, filtres et contrôles de saisie. |
| **Registre RA (GMR)** / **Registre Fairtrade** | Affichent les onglets d'origine sans modification, et permettent de les exporter. |
| **Remplissage par planteur** | Remplit la feuille « par planteur » à partir de « par plantation ». Aussi disponible en Tkinter. |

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

L'application cherche les fichiers dans le dossier du projet et dans le dossier Téléchargements. On peut aussi les importer depuis chaque page.

| Fichier attendu | Onglets utilisés |
|---|---|
| Registre OCEAN (`CI_*.xlsx`) | `Per farm`, `Per farmer` |
| Référentiel RA (`Registre_RA*.xlsx`) | `1. l'exploitation agricole`, `2. Produit agricole certifié`, `3. Unité agricole` |
| Référentiel Fairtrade (`*Fairtrade*.xlsx`) | `Producteurs`, `Plantations` |
| Référence du registre (`REFERENCE*REGISTRE*.xlsx`) | `Per farm`, `Per farmer` (en-têtes seulement) |

## Règles principales

**Conformité**
- Avant comparaison, les codes sont nettoyés : espaces de début et de fin retirés, casse ignorée.
- Un code retrouvé seulement à un format près (tirets, zéros de tête, espaces internes) est signalé comme anomalie.
- Taux de conformité = codes trouvés exactement ÷ codes OCEAN distincts.

**Nouveau registre**
- On retire les planteurs absents à la fois du RA et du FT.
- On retire ensuite les planteurs restés sans plantation : chaque planteur gardé a au moins une plantation.

**Complétion selon la référence**
- Colonne présente dans le registre : elle est laissée telle quelle. Colonne absente : elle est ajoutée et remplie.
- Remplissage de « Per farmer » à partir de ses plantations dans « Per farm » :
  - surface, estimation et rendement : sommes ;
  - nombre de plantations : comptage ;
  - genre, section, entrepôt, coopérative, pays, type : valeur dominante par surface.
- Certification :
  - « RA » si toutes les plantations du planteur sont « RA » ;
  - sinon « FT/RA », « FT » ou « RA » selon sa présence dans les référentiels.

Les règles détaillées sont décrites en tête des modules `traca/domaine/conformite.py` et `traca/domaine/completion.py`.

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
    streamlit/              pages et composants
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
