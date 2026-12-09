"""Cas d'usage : remplir la feuille « par planteur » à partir de « par plantation ».

Le fichier d'origine n'est jamais modifié : le résultat est écrit dans un autre fichier
(par défaut « … - rempli.xlsx »), avec une feuille « Anomalies »."""

from __future__ import annotations

import io
import os

from traca.domaine.regroupement import (RULE_ALL, RULE_DOMINANT, RULE_RA, controler_planteurs,
                                        regrouper_plantations)
from traca.infrastructure import fichiers
from traca.infrastructure.excel.classeur_planteurs import (DST_COLS, NOM_COLS, SHEET_DST_NOMS, ClasseurPlanteurs,
                                                           find_col, find_sheet)

__all__ = ["RULE_ALL", "RULE_DOMINANT", "RULE_RA", "registres_a_remplir", "remplir_par_planteur",
           "remplir_pour_affichage"]



def registres_a_remplir():
    """Classeurs .xlsx du dossier du projet proposés au remplissage (hors fichiers déjà remplis)."""
    return fichiers.registres_a_remplir()


def remplir_par_planteur(source, destination=None, section_rule: str = RULE_DOMINANT,
                         cert_rule: str = RULE_DOMINANT, log=print) -> dict:
    """source / destination : chemin ou fichier ouvert (octets). Renvoie un résumé et la liste des anomalies."""
    log(f"Lecture de {os.path.basename(source) if isinstance(source, str) else 'fichier importé'} ...")
    classeur = ClasseurPlanteurs(source)
    regroupement = regrouper_plantations(classeur.plantations(), section_rule, cert_rule)
    log(f"{regroupement.nb_plantations} plantations / {len(regroupement.groupes)} producteurs.")
    if classeur.colonnes_ajoutees:
        log("Colonnes ajoutées à « par planteur » : " + ", ".join(classeur.colonnes_ajoutees))

    anomalies = regroupement.anomalies + controler_planteurs(classeur.planteurs(), regroupement)
    filled, missing = classeur.ecrire_planteurs(regroupement)
    classeur.ecrire_anomalies(anomalies)

    if destination is None:
        base, ext = os.path.splitext(source)
        destination = f"{base} - rempli{ext}"
    classeur.enregistrer(destination)

    log(f"{filled} planteurs remplis, {missing} sans plantation, {len(anomalies)} anomalie(s).")
    log(f"Fichier enregistré : {destination}")
    return {"out": destination, "filled": filled, "missing": missing, "anomalies": len(anomalies),
            "anomalies_list": anomalies, "plantations": regroupement.nb_plantations,
            "colonnes_ajoutees": classeur.colonnes_ajoutees}


def remplir_pour_affichage(data: bytes, section_rule: str, cert_rule: str):
    """Pour l'écran : (octets du fichier rempli, feuille « par planteur », anomalies, nb de plantations,
    noms des colonnes code et nom du producteur dans la feuille)."""
    import pandas as pd  # import local : la fenêtre Tkinter n'a pas besoin de pandas

    out = io.BytesIO()
    res = remplir_par_planteur(io.BytesIO(data), out, section_rule, cert_rule, log=lambda _m: None)
    out_bytes = out.getvalue()
    feuilles = pd.ExcelFile(io.BytesIO(out_bytes)).sheet_names
    planteurs = pd.read_excel(io.BytesIO(out_bytes), sheet_name=find_sheet(feuilles, SHEET_DST_NOMS))
    planteurs.columns = [str(c).strip() for c in planteurs.columns]
    entetes = list(planteurs.columns)
    i_code = find_col(entetes, *DST_COLS["id"])
    i_nom = find_col(entetes, *NOM_COLS)
    colonnes = {"code": entetes[i_code] if i_code is not None else entetes[0],
                "nom": entetes[i_nom] if i_nom is not None else None}
    anomalies = pd.DataFrame(res["anomalies_list"],
                             columns=["Type d'anomalie", "Code producteur", "Détail", "Remarque"])
    return out_bytes, planteurs, anomalies, res["plantations"], colonnes
