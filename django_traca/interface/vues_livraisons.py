"""Pages des livraisons : Livraisons, Contrôle registre, SUIVI TRACA. Mêmes règles que la version Streamlit."""

from __future__ import annotations

import re

import pandas as pd
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render

from traca.application import gmr as cas_gmr
from traca.application import sources
from traca.application import suivi as cas_suivi
from traca.application import suivi_traca as cas_traca
from traca.domaine import suivi_traca as stt
from traca.domaine.codes import clean_code
from traca.domaine.controle_registre import AU_REGISTRE, HORS_REGISTRE
from traca.infrastructure import saisies_json

from . import calculs
from .affichage import (A_VERIFIER, ANOMALIE, CONFORME, PDF, _cellule, alerte, barres, fichier, fmt, message,
                        metrique, multi, pct, tableau)
from .commun import erreur, manque
from .espace import FichierRefuse, espace_de

SUGG = "Code registre suggéré"
EXEMPLE_LIVRAISON = pd.DataFrame({
    "Export lot N°/Connaissement": ["LOT-001", "LOT-001", "LOT-002"],
    "Date of purchase from cooperative": ["08/09/2026", "08/09/2026", "15/09/2026"],
    "Farmer_ID": ["COOP-0001", "COOP-0002", "COOP-0001"],
    "Farm_ID": ["COOP-0001-P1", "COOP-0002-P1", "COOP-0001-P2"],
    "Net Weight (KG)": [640, 320, 512],
    "Nb Sacs": [10, 5, 8],
    "Exporter": ["EXPORTATEUR A", "EXPORTATEUR A", "EXPORTATEUR B"],
})


def _manque_livraisons(request, manques, montre):
    r = manque(request, manques, montre, exemple_livraison=True)
    return r


def resume_source(src: calculs.Source) -> dict:
    """« Données utilisées » + lignes de livraison corrigées ou non comptées (comme la version Streamlit)."""
    reg, liv = src.reg, src.liv
    morceaux = [f"Registre : {src.registre_nom} · {fmt(reg['code'].nunique())} planteurs" if len(reg)
                else "Registre : aucun"]
    if len(liv):
        periode = ""
        if liv["date"].notna().any():
            periode = f" · {liv['date'].min():%d/%m/%Y} → {liv['date'].max():%d/%m/%Y}"
        morceaux.append(f"Livraisons : {src.livraisons_nom} · {fmt(len(liv))} lignes · {fmt(liv['poids'].sum())} kg · "
                        f"{liv['lot'].nunique()} lot(s){periode}")
    else:
        morceaux.append("Livraisons : aucune")
    details = []
    if src.sans_code:
        poids = sum(s["Poids (kg)"] for s in src.sans_code)
        details.append({"titre": f"{len(src.sans_code)} ligne(s) de livraison sans code planteur ni code plantation "
                                 f"({fmt(poids)} kg) : non comptées", "genre": "error",
                        "texte": "Ces livraisons ne peuvent être rattachées à aucun planteur : complétez le Farmer_ID ou "
                                 "le Farm_ID dans le fichier de livraison.",
                        "table": tableau(pd.DataFrame(src.sans_code), taille=0)})
    per_farm = liv[liv["code_per_farm"] != ""] if "code_per_farm" in liv else liv.iloc[0:0]
    if len(per_farm):
        details.append({"titre": f"{len(per_farm)} ligne(s) de livraison attribuée(s) au planteur de leur code "
                                 f"plantation dans « Per farm » ({per_farm['code_per_farm'].nunique()} Farmer_ID livré(s) "
                                 "corrigé(s))", "genre": "info",
                        "texte": "Le planteur d'une livraison est celui que l'onglet « Per farm » du registre chargé donne "
                                 "pour son code plantation (Farm_ID).",
                        "table": tableau(pd.DataFrame({
                            "Farmer_ID livré": per_farm["farmer_id_brut"], "Code plantation": per_farm["farm_id_brut"],
                            "Planteur dans Per farm": per_farm["farmer_id"], "Lot": per_farm["lot"],
                            "Poids (kg)": per_farm["poids"], "Fichier": per_farm["fichier"]}), taille=200)})
    deduits = liv[liv["code_deduit"]] if "code_deduit" in liv else liv.iloc[0:0]
    corriges = liv[liv["code_rapproche"] != ""] if "code_rapproche" in liv else liv.iloc[0:0]
    if len(deduits) or len(corriges):
        titre = []
        if len(deduits):
            titre.append(f"{len(deduits)} ligne(s) sans Farmer_ID : code déduit de la plantation")
        if len(corriges):
            titre.append(f"{corriges['farmer_id'].nunique()} code(s) planteur écrit(s) autrement que dans le registre : "
                         "rapprochés")
        detail = pd.concat([deduits.assign(Cas="Farmer_ID vide → déduit du Farm_ID"),
                            corriges.assign(Cas="Code écrit autrement → code du registre")])
        details.append({"titre": " · ".join(titre), "genre": "info",
                        "texte": "Rapprochement automatique : même code à un espace, un tiret ou un zéro de tête près "
                                 "(ex. « YEYAFT 0451 » → YEYAFT451). Corrigez la saisie dans les fichiers de livraison.",
                        "table": tableau(pd.DataFrame({
                            "Cas": detail["Cas"], "Écrit dans la livraison": detail["farmer_id_brut"],
                            "Code plantation": detail["farm_id_brut"], "Code retenu": detail["farmer_id"],
                            "Lot": detail["lot"], "Poids (kg)": detail["poids"], "Fichier": detail["fichier"]}),
                            taille=200)})
    return {"texte": "  |  ".join(morceaux), "details": details, "ignores": src.ignores}


def _source(request, registre_requis=True, livraisons_requises=True, montre=None):
    """(source, None) ou (None, réponse à renvoyer : fichiers manquants ou erreur de lecture)."""
    esp = espace_de(request)
    try:
        return esp, calculs.source(esp, registre_requis, livraisons_requises), None
    except calculs.Manque as m:
        return esp, None, _manque_livraisons(request, m.manques, montre)
    except Exception as exc:  # noqa: BLE001 - classeur illisible : message clair
        return esp, None, erreur(request, "Lecture impossible", f"{exc} — corrigez les fichiers dans « Fichiers de la "
                                                                 "campagne ».")


# ================================================================== Livraisons
def livraisons(request):
    esp, src, rep = _source(request, registre_requis=False, montre=[
        "toutes les lignes de livraison, avec des filtres par lot, exportateur, période et planteur ;",
        "les contrôles ligne par ligne : hors registre, Farm_ID incohérent, doublons, poids nul ou illisible ;",
        "les synthèses par lot, par jour et par fichier, à télécharger en Excel."])
    if rep:
        return rep
    df = calculs.memo("livraisons_controlees", src.cle, calcul=lambda: cas_suivi.livraisons_controlees(src.reg, src.liv))
    registre_charge = len(src.reg) > 0
    dates = df["Date of purchase from cooperative"]
    dmin, dmax = dates.min(), dates.max()
    metriques = [metrique("Lignes de livraison", fmt(len(df))),
                 metrique("Poids net livré (t)", fmt(df["Net Weight (KG)"].sum() / 1000, 1)),
                 metrique("Producteurs livreurs", fmt(df["Farmer_ID"].nunique())),
                 metrique("Lots d'export", fmt(df["Lot"].nunique())),
                 metrique("Période", f"{dmin:%d/%m/%y} → {dmax:%d/%m/%y}" if pd.notna(dmin) else "—"),
                 alerte("Lignes à contrôler", int((df["Contrôle"] != "").sum()), ok="aucune",
                        aide="Choisissez un « Contrôle » dans les filtres ci-dessous pour les afficher.")]
    alertes = []
    if registre_charge:
        hors = df[df["Au registre"] == HORS_REGISTRE]
        if len(hors):
            alertes.append(message("warning", f"{fmt(hors['Farmer_ID'].nunique())} producteur(s) ont livré sans être "
                                   f"dans le registre ({fmt(hors['Net Weight (KG)'].sum())} kg). Contrôle « Hors "
                                   "registre » ci-dessous, détail et export sur la page « Contrôle registre »."))
        else:
            alertes.append(message("success", "Tous les producteurs qui ont livré sont dans le registre."))
    else:
        alertes.append(message("info", "Chargez un registre (Fichiers de la campagne) pour savoir si chaque producteur "
                                       "livreur y figure."))
    lots_tries = df.groupby("Lot")["Date of purchase from cooperative"].min().sort_values().index.tolist()
    lots, exps = multi(request, "lot"), multi(request, "exp")
    d0, d1, q = request.GET.get("d0", ""), request.GET.get("d1", ""), request.GET.get("q", "").strip()
    types_ctrl = (["Hors registre"] if registre_charge else []) + [
        "Farm_ID ≠ planteur", "Code corrigé", "Farmer_ID vide", "Doublon exact", "Poids nul", "Poids illisible"]
    ctrl = [t for t in multi(request, "ctrl") if t in types_ctrl]
    vue = df
    if lots:
        vue = vue[vue["Lot"].isin(lots)]
    if exps:
        vue = vue[vue["Exporter"].astype(str).isin(exps)]
    try:
        if d0:
            vue = vue[vue["Date of purchase from cooperative"] >= pd.Timestamp(d0)]
        if d1:
            vue = vue[vue["Date of purchase from cooperative"] < pd.Timestamp(d1) + pd.Timedelta(days=1)]
    except ValueError:
        pass
    if q:
        vue = vue[vue["Farmer_ID"].str.contains(q, case=False, regex=False)
                  | vue["Farm_ID"].str.contains(q, case=False, regex=False)]
    if ctrl:
        vue = vue[vue["Contrôle"].apply(lambda c: any(t in c for t in ctrl)).astype(bool)]
    if request.GET.get("telecharger"):
        return fichier(cas_suivi.exporter_livraisons(vue), "Livraison.xlsx")

    synthese = request.GET.get("synthese", "lot")
    graphe, table_s = [], None
    if synthese == "jour":
        s = (vue.dropna(subset=["Date of purchase from cooperative"])
             .groupby(vue["Date of purchase from cooperative"].dt.normalize())
             .agg(Poids_kg=("Net Weight (KG)", "sum"), Lignes=("Net Weight (KG)", "size"))
             .reset_index().rename(columns={"Date of purchase from cooperative": "Date"}))
        graphe = barres(s, "Date", "Poids_kg")
        table_s = tableau(s.rename(columns={"Poids_kg": "Poids net (kg)"}), request, param="p_s", formats={"Poids net (kg)": 0})
    elif synthese == "fichier":
        s = (vue.groupby("Source.Name", dropna=False)
             .agg(Lots=("Lot", lambda x: ", ".join(sorted(set(x)))), Lignes=("Net Weight (KG)", "size"),
                  Poids_kg=("Net Weight (KG)", "sum"))
             .reset_index().rename(columns={"Source.Name": "Fichier", "Poids_kg": "Poids net (kg)"}))
        table_s = tableau(s, taille=0, formats={"Poids net (kg)": 0})
    else:
        synthese = "lot"
        s = (vue.groupby("Lot")
             .agg(Début=("Date of purchase from cooperative", "min"), Fin=("Date of purchase from cooperative", "max"),
                  Exportateur=("Exporter", lambda x: ", ".join(sorted(set(x.dropna().astype(str))))),
                  Lignes=("Net Weight (KG)", "size"), Producteurs=("Farmer_ID", "nunique"),
                  Poids_kg=("Net Weight (KG)", "sum"), Sacs=("Nb Sacs", "sum"))
             .reset_index().sort_values("Début"))
        graphe = barres(s, "Lot", "Poids_kg")
        table_s = tableau(s.rename(columns={"Poids_kg": "Poids net (kg)"}), taille=0, formats={"Poids net (kg)": 0})
    return render(request, "interface/livraisons.html", {
        "source": resume_source(src), "metriques": metriques, "alertes": alertes,
        "lots_tries": lots_tries, "lots": lots, "exps_toutes": sorted(df["Exporter"].dropna().astype(str).unique()),
        "exps": exps, "d0": d0, "d1": d1, "dmin": f"{dmin:%Y-%m-%d}" if pd.notna(dmin) else "",
        "dmax": f"{dmax:%Y-%m-%d}" if pd.notna(dmax) else "", "q": q, "types_ctrl": types_ctrl, "ctrl": ctrl,
        "table": tableau(vue.drop(columns=["Lot"]), request, formats={"Net Weight (KG)": 0, "Nb Sacs": 0}),
        "resume": f"{fmt(len(vue))} ligne(s) · {fmt(vue['Net Weight (KG)'].sum())} kg · "
                  f"{fmt(vue['Farmer_ID'].nunique())} producteur(s) · {vue['Lot'].nunique()} lot(s)",
        "synthese": synthese, "graphe": graphe, "table_s": table_s})


# ================================================================== Contrôle registre
def controle_registre(request):
    reference = "RA" if request.GET.get("reference") == "RA" else "OCEAN"
    esp, src, rep = _source(request, registre_requis=reference == "OCEAN", montre=[
        "les producteurs qui ont livré sans être dans le registre, avec le code du registre suggéré ;",
        "le détail des livraisons de chaque producteur ;",
        "les planteurs du registre qui n'ont pas livré, et le bilan hors registre par lot."])
    if rep:
        return rep
    reg, liv, nom_source, cle = src.reg, src.liv, src.nom, src.cle
    info_ra = ""
    if reference == "RA":
        if not esp.a("ra"):
            return _manque_livraisons(request, ["le registre RA (annexe S13 : onglets 1, 2 et 3)"], [])
        try:
            reg = calculs.memo("registre_ra", esp.empreinte("ra"),
                               calcul=lambda: cas_gmr.registre_pour_controle(esp.octets("ra")))
        except (ValueError, KeyError) as exc:
            return erreur(request, "Lecture du registre RA impossible", str(exc))
        liv0 = liv
        liv = calculs.memo("rapproche_ra", cle, esp.empreinte("ra"), calcul=lambda: sources.rapprocher(reg, liv0))
        cle = cle + ("ra", esp.empreinte("ra"))
        nom_source = f"registre RA {esp.nom('ra')} + {src.livraisons_nom} de livraison"
        info_ra = (f"Contrôle par rapport au **registre RA** « {esp.nom('ra')} » : {fmt(reg['code'].nunique())} "
                   "membres. « Au registre » = membre du RA ; « Hors registre » = a livré sans être membre du RA.")
    lots_tries = liv.groupby("lot")["date"].min().sort_values().index.tolist()
    lots = [x for x in multi(request, "lot") if x in lots_tries]
    if lots:
        liv = liv[liv["lot"].isin(lots)]
    reg_c, liv_c = reg, liv
    controle, par_lot = calculs.memo("controle", cle, tuple(lots), calcul=lambda: (
        cas_suivi.controler_livreurs(reg_c, liv_c), cas_suivi.hors_registre_lot_par_lot(reg_c, liv_c)))
    sans = calculs.memo("sans_livraison", cle, tuple(lots), calcul=lambda: cas_suivi.sans_livraison(reg_c, liv_c))
    au = controle[controle["Au registre"] == AU_REGISTRE]
    hors = controle[controle["Au registre"] == HORS_REGISTRE]
    poids_total, poids_hors = controle["Poids livré (kg)"].sum(), hors["Poids livré (kg)"].sum()
    avec_sugg = hors[hors[SUGG] != ""]
    nb_reg = reg["code"].nunique()
    dans_lots = " dans les lots sélectionnés" if lots else ""

    # filtres des producteurs
    statut = request.GET.get("statut") or ("Hors registre" if len(hors) else "Tous")
    sugg = request.GET.get("sugg", "Toutes")
    q = request.GET.get("q", "").strip()
    vue = controle
    if statut == "Hors registre":
        vue = vue[vue["Au registre"] == HORS_REGISTRE]
    elif statut == "Au registre":
        vue = vue[vue["Au registre"] == AU_REGISTRE]
    if statut != "Au registre" and sugg != "Toutes":
        avec = vue[SUGG] != ""
        vue = vue[avec if sugg == "Avec suggestion" else ~avec & (vue["Au registre"] == HORS_REGISTRE)]
    if q:
        vue = vue[vue["Farmer_ID"].str.contains(q, case=False, regex=False)
                  | vue["Plantations livrées"].str.contains(q, case=False, regex=False)
                  | vue[SUGG].str.contains(q, case=False, regex=False)]
    vue = vue.reset_index(drop=True)
    # planteurs sans livraison
    sections_sl, q_sl = multi(request, "sl_section"), request.GET.get("sl_q", "").strip()
    vue_sans = sans
    if sections_sl:
        vue_sans = vue_sans[vue_sans["Section"].astype(str).isin(sections_sl)]
    if q_sl:
        vue_sans = vue_sans[vue_sans["Code planteur"].astype(str).str.contains(q_sl, case=False, regex=False)
                            | vue_sans["Nom"].astype(str).str.contains(q_sl, case=False, regex=False)]

    quoi = request.GET.get("telecharger")
    jour = f"{pd.Timestamp.today():%Y-%m-%d}"
    if quoi == "hors":
        portee = f"{len(lots)} lot(s) sélectionné(s)" if lots else "tous les lots"
        return fichier(cas_suivi.exporter_hors_registre(reg, liv, f"{nom_source} — {portee}"), f"Hors_registre_{jour}.xlsx")
    if quoi == "affiches":
        return fichier(cas_suivi.exporter_controle_registre(vue), "Controle_registre_livreurs.xlsx")
    if quoi == "sans":
        return fichier(cas_suivi.exporter_sans_livraison(vue_sans), f"Registre_sans_livraison_{jour}.xlsx")

    metriques = [
        metrique("Producteurs livreurs", fmt(len(controle)), aide=f"{len(par_lot)} lot(s)"),
        metrique("Au registre", pct(len(au) / len(controle)) if len(controle) else "—",
                 f"{fmt(len(au))} sur {fmt(len(controle))}", "gray",
                 "Part des producteurs livreurs présents dans le registre"),
        alerte("Hors registre", len(hors), grave=True, ko=f"{fmt(len(avec_sugg))} avec suggestion",
               aide="Producteurs qui ont livré sans figurer dans le registre"),
        alerte("Poids hors registre", int(poids_hors), valeur=f"{fmt(poids_hors)} kg", grave=True,
               ko=f"{pct(poids_hors / poids_total)} du livré" if poids_total else "à vérifier",
               aide="Poids livré par des producteurs absents du registre"),
        alerte("Planteurs sans livraison", len(sans), ok="tous ont livré",
               ko=f"{pct(len(sans) / nb_reg)} du registre" if nb_reg else "à vérifier",
               aide="Planteurs du registre qui n'ont pas livré" + dans_lots)]
    alertes = []
    if len(hors):
        alertes.append(message("error", f"**{fmt(len(hors))} producteur(s)** ont livré **{fmt(poids_hors)} kg** sans "
                               "figurer dans le " + (f"registre ({pct(poids_hors / poids_total)} du poids livré). "
                                                     if poids_total else "registre. ")
                               + (f"Pour {fmt(len(avec_sugg))} d'entre eux, un code du registre est suggéré (plantation "
                                  "connue ou code très proche) : vérifiez la saisie." if len(avec_sugg) else
                                  "Aucun code proche n'existe dans le registre : ces producteurs sont à enregistrer "
                                  "(ou leurs livraisons à vérifier)."), "Livreurs hors registre"))
    else:
        alertes.append(message("success", f"Les {fmt(len(controle))} producteurs qui ont livré sont tous dans le "
                               "registre.", "Aucun livreur hors registre"))
    if len(sans):
        alertes.append(message("info", f"**{fmt(len(sans))} planteur(s) du registre** sur {fmt(nb_reg)} "
                               f"({pct(len(sans) / nb_reg)}) n'ont pas livré{dans_lots} — estimation non livrée : "
                               f"**{fmt(sans['Estimation (kg)'].sum())} kg**. Voir « Planteurs du registre sans "
                               "livraison » plus bas."))
    else:
        alertes.append(message("info", f"Les {fmt(nb_reg)} planteurs du registre ont tous livré{dans_lots}."))

    # producteur choisi : ses livraisons
    choisi, livraisons_choisi = request.GET.get("producteur", ""), None
    titre_choisi = ""
    if choisi and choisi in set(controle["Farmer_ID"]):
        p = controle[controle["Farmer_ID"] == choisi].iloc[0]
        titre_choisi = f"Livraisons de {choisi}"
        if p["Au registre"] == HORS_REGISTRE:
            titre_choisi += " — absent du registre"
            if p[SUGG]:
                titre_choisi += f" (suggestion : {p[SUGG]} {p['Nom au registre'] or ''}, {p['Raison de la suggestion']})"
        livraisons_choisi = tableau(cas_suivi.livraisons_du_producteur(liv, choisi), taille=0,
                                    formats={"Poids (kg)": 0, "Sacs": 0})
    q_lien = request.GET.copy()

    def lien_producteur(v):
        q2 = q_lien.copy()
        q2["producteur"] = v
        return "?" + q2.urlencode() + "#livraisons-producteur"
    vides = [c for c in (SUGG, "Raison de la suggestion") if not vue[c].ne("").any()]
    source = resume_source(src)
    if reference == "RA":  # « Données utilisées » : le registre de contrôle est le registre RA, pas le registre OCEAN
        morceaux = source["texte"].split("  |  ")
        morceaux[0] = f"Registre de contrôle : registre RA {esp.nom('ra')} · {fmt(nb_reg)} membres"
        source = {**source, "texte": "  |  ".join(morceaux)}
    return render(request, "interface/controle_registre.html", {
        "source": source, "reference": reference,
        "info_ra": [message("info", info_ra, "Contrôle avec le registre RA")] if info_ra else [], "lots_tries": lots_tries,
        "lots": lots, "metriques": metriques, "alertes": alertes, "a_hors": len(hors) > 0,
        "nb_hors": fmt(len(hors)), "statut": statut, "sugg": sugg, "q": q,
        "statuts": ["Hors registre", "Au registre", "Tous"], "suggs": ["Toutes", "Avec suggestion", "Sans suggestion"],
        "table": tableau(vue.drop(columns=vides), request, formats={"Poids livré (kg)": 0},
                         liens={"Farmer_ID": lien_producteur}),
        "resume": f"{fmt(len(vue))} producteur(s) · {fmt(vue['Poids livré (kg)'].sum())} kg",
        "choisi": titre_choisi, "livraisons_choisi": livraisons_choisi,
        "sans_vide": sans.empty, "nb_sans": fmt(len(sans)), "nb_reg": fmt(nb_reg), "dans_lots": dans_lots,
        "sections_sl_toutes": sorted(sans["Section"].dropna().astype(str).unique()) if len(sans) else [],
        "sections_sl": sections_sl, "q_sl": q_sl,
        "table_sans": tableau(vue_sans, request, param="p_sl", formats={"Surface (ha)": 2, "Estimation (kg)": 0}),
        "resume_sans": f"{fmt(len(vue_sans))} planteur(s) · {fmt(vue_sans['Surface (ha)'].sum(), 2)} ha · "
                       f"{fmt(vue_sans['Estimation (kg)'].sum())} kg estimés" if len(sans) else "",
        "barres_lots": barres(par_lot, "Lot", "Poids hors registre (kg)", ANOMALIE.couleur)
        if par_lot["Poids hors registre (kg)"].sum() > 0 else [],
        "par_lot": tableau(par_lot, taille=0, formats={"Poids livré (kg)": 0, "Poids hors registre (kg)": 0,
                                                       "Part hors registre": "pct"})})


# ================================================================== SUIVI TRACA
COL_RE = re.compile(r"^Ch\.(\d+) · (.+) · (NBRE SACS|N° BA)$")
LOT_RE = re.compile(r"^Ch\.(\d+) · (.+) · (DATE|POIDS|NBRE SACS|N° BA)$")
SOUS_LIBELLES = {"DATE": "Date", "POIDS": "Poids (kg)", "NBRE SACS": "Sacs", "N° BA": "N° BA"}
TAILLE_PAGE_SUIVI = 50


def _saisies(esp) -> dict:
    if cas_traca.saisies_sur_disque():  # en local : le même fichier que la version Streamlit
        return cas_traca.charger_saisies()
    return saisies_json.charger_saisies(esp.fichier_saisies)


def _enregistrer(esp, saisies: dict) -> None:
    if cas_traca.saisies_sur_disque():
        cas_traca.enregistrer_saisies(saisies)
    else:
        saisies_json.enregistrer_saisies(esp.fichier_saisies, saisies)


def _sacs(valeur: str):
    valeur = valeur.strip().replace("\u00a0", "").replace(" ", "")
    if not valeur:
        return None
    n = int(float(valeur.replace(",", ".")))
    if n < 0:
        raise ValueError
    return n


def _texte_sacs(v) -> str:
    if v is None or (not isinstance(v, str) and pd.isna(v)) or v == "":
        return ""
    try:
        return str(int(float(v)))
    except (TypeError, ValueError):
        return str(v)


def suivi_traca(request):
    esp, src, rep = _source(request, montre=[
        "la feuille « SUIVI TRACA » : une ligne par planteur, un bloc par chargement (date, poids, sacs, N° BA) ;",
        "le pourcentage livré par rapport à l'estimation, avec l'alerte de dépassement à 70 % ;",
        "la saisie des sacs et des N° BA, et l'export Excel à la même mise en page."])
    if rep:
        return rep
    e_classeur = esp.empreinte(src.classeur) if src.classeur else None
    lots_feuille, notes, saisies_classeur, titre = calculs.memo(
        "mise_en_page", e_classeur,
        calcul=lambda: cas_traca.lire_mise_en_page(esp.octets(src.classeur) if src.classeur else None))
    if src.classeur is None:
        titre = "SUIVI LIVRAISON (RA) 26-27"
    saisies = {**saisies_classeur, **_saisies(esp)}
    ajouter = request.GET.get("ajouter", "1") != "0"
    res = calculs.memo("construire", src.cle, ajouter,
                       calcul=lambda: cas_traca.construire(src.reg, src.liv, lots_feuille, notes, ajouter))
    lots: list[str] = res["lots"]
    ind = res["ind"]

    # ---------------------------------------------------------------- saisies (POST)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "saisies":
            erreurs, n = [], 0
            for cle_champ, code in request.POST.items():
                if not cle_champ.startswith("cle_"):
                    continue
                k = cle_champ[4:]
                for i, lot in enumerate(lots, start=1):
                    if f"s_{k}_{i}" not in request.POST and f"b_{k}_{i}" not in request.POST:
                        continue
                    entree = dict(saisies.get((code, lot), {}))
                    try:
                        entree["sacs"] = _sacs(request.POST.get(f"s_{k}_{i}", ""))
                    except ValueError:
                        erreurs.append(f"{code} · {lot}")
                        continue
                    entree["ba"] = request.POST.get(f"b_{k}_{i}", "").strip()[:60] or None
                    if entree != saisies.get((code, lot), {"sacs": None, "ba": None}):
                        saisies[(code, lot)] = entree
                        n += 1
            _enregistrer(esp, saisies)
            if n:
                messages.success(request, f"{fmt(n)} saisie(s) enregistrée(s).")
            if erreurs:
                messages.error(request, "NBRE SACS doit être un nombre entier positif : " + ", ".join(erreurs[:10]))
        elif action == "reprise" and request.FILES.get("feuille"):
            f = request.FILES["feuille"]
            try:
                if f.size > settings.TRACA_TAILLE_MAX:
                    raise FichierRefuse("La feuille dépasse 50 Mo.")
                data = f.read()
                if not data.startswith(b"PK\x03\x04"):
                    raise FichierRefuse("Ce fichier n'est pas un classeur Excel valide.")
                reprises = cas_traca.saisies_de_feuille(data)
            except FichierRefuse as exc:
                messages.error(request, str(exc))
            except Exception as exc:  # noqa: BLE001 - fichier abîmé
                messages.error(request, f"Lecture impossible : {exc}")
            else:
                if reprises is None:
                    messages.error(request, "Ce classeur n'a pas de feuille « SUIVI TRACA ».")
                else:
                    saisies.update(reprises)
                    _enregistrer(esp, saisies)
                    messages.success(request, f"{fmt(len(reprises))} saisie(s) reprise(s) de la feuille importée.")
        return redirect(request.get_full_path())

    table = stt.apply_saisies(res["table"], lots, saisies)
    ordre = request.GET.get("ordre") if request.GET.get("ordre") in stt.ORDRES else stt.ORDRE_LIVRES
    table = stt.trier(table, ordre)
    tot = stt.totals(table)
    controle_reg = calculs.controle_livreurs(src)
    sugg = dict(zip(controle_reg["Farmer_ID"].map(clean_code), controle_reg["Code registre suggéré"]))
    CTRL = stt.CONTROLE_COL
    table = table.copy()
    signale = table[CTRL].map(stt.est_signale).astype(bool)
    table["CODE REGISTRE SUGGÉRÉ"] = [sugg.get(c, "") if v == stt.CTRL_ABSENT else ""
                                      for c, v in zip(table["_cle"], table[CTRL])]

    quoi = request.GET.get("telecharger")
    if quoi == "excel":
        return fichier(cas_traca.exporter(table, lots, ind, titre), "SUIVI TRACA 25-26.xlsx")
    if quoi == "pdf":
        contenu = cas_traca.rapport_pdf(table, lots, src.reg, src.liv, titre,
                                        [("Registre", src.registre_nom or src.nom), ("Livraisons", src.livraisons_nom)],
                                        sugg)
        return fichier(contenu, f"Rapport suivi traçabilité {pd.Timestamp.now():%Y-%m-%d}.pdf", PDF)

    if quoi == "anomalies":
        # toujours avec les producteurs livrés absents du registre (feuille « Hors registre »), quel que soit l'affichage
        t_ano = table
        if not ajouter:
            r2 = calculs.memo("construire", src.cle, True,
                              calcul=lambda: cas_traca.construire(src.reg, src.liv, lots_feuille, notes, True))
            t_ano = stt.apply_saisies(r2["table"], r2["lots"], saisies).copy()
            t_ano["CODE REGISTRE SUGGÉRÉ"] = [sugg.get(c, "") if v == stt.CTRL_ABSENT else ""
                                              for c, v in zip(t_ano["_cle"], t_ano[CTRL])]
        return fichier(cas_traca.anomalies_excel(t_ano, src.nom),
                       f"Anomalies SUIVI TRACA {pd.Timestamp.now():%Y-%m-%d}.xlsx")
    nb_au = int((controle_reg["Au registre"] == AU_REGISTRE).sum())
    metriques = [
        metrique("Producteurs ayant livré", fmt(src.liv["farmer_id"].nunique()), f"{fmt(nb_au)} au registre", "gray"),
        alerte("Producteurs hors registre", int(ind["hors_producteurs"]), grave=True,
               aide="Producteurs présents dans les livraisons mais absents du registre chargé"),
        alerte("Poids hors registre", int(ind["hors_poids"]), valeur=f"{fmt(ind['hors_poids'])} kg", grave=True,
               aide="Poids livré par des producteurs absents du registre"),
        alerte("Lignes hors registre", int(ind["hors_lignes"]), ok="aucune", grave=True,
               aide="Lignes de livraison de producteurs absents du registre"),
        alerte("Écart livraisons − suivi", int(round(abs(ind["ecart"]))), valeur=f"{fmt(ind['ecart'])} kg",
               aide="Poids des fichiers de livraison moins poids repris dans le suivi : doit être 0."),
        alerte("Farm_ID ≠ code planteur", int(ind["lignes_incoherentes"]), ok="aucune",
               aide="Lignes de livraison dont le code plantation ne correspond pas au code planteur"),
        alerte("Codes en double dans le registre", int(ind["doublons_registre"]))]
    totaux = [metrique("Surface cacao (ha)", fmt(tot["Sup. cacao (Ha)"], 2)),
              metrique("Estimation (kg)", fmt(tot["Estimation (Kg)"])),
              metrique("Livraisons", fmt(tot["NBRE DE LIVRAISON"])),
              metrique("Livré 2025-2026 (kg)", fmt(tot["LIV TOTAL 2025-2026 (Kg)"])),
              metrique("Reste à livrer (kg)", fmt(tot["RESTE A LIVRER (Kg)"])),
              metrique("Sacs", fmt(tot["NBRE SACS TOTAL"]), aide="Somme des NBRE SACS de tous les chargements.")]
    alertes = []
    if signale.any():
        a_signaler = table[signale]
        absents = a_signaler[a_signaler[CTRL] == stt.CTRL_ABSENT]
        ecrits = a_signaler[a_signaler[CTRL].str.startswith(stt.CTRL_ECRIT)]
        per_farm = a_signaler[a_signaler[CTRL].str.startswith(stt.CTRL_PER_FARM)]
        morceaux = []
        if len(absents):
            liste = ", ".join(absents["CODE PLANTEUR LIVRAISON"].head(15))
            morceaux.append(f"**{len(absents)} code(s) planteur de livraison absent(s) du registre** : {liste}"
                            + (" …" if len(absents) > 15 else ""))
        if len(ecrits):
            morceaux.append(f"**{len(ecrits)} code(s) écrit(s) autrement qu'au registre** (majuscules/minuscules)")
        if len(per_farm):
            morceaux.append(f"**{len(per_farm)} planteur(s) retrouvé(s) par le code plantation dans « Per farm »** : "
                            "le Farmer_ID livré était un autre code (corrigé dans le suivi)")
        if (a_signaler[CTRL] == stt.CTRL_SANS_REG).any():
            morceaux.append("Registre non chargé : impossible de vérifier les codes planteur de livraison.")
        alertes.append(message("warning", "\n".join(morceaux) + "\nFiltrez « Contrôle code livraison » sur « À "
                               "signaler » pour les voir.", "Contrôle CODE PLANTEUR LIVRAISON"))
    elif (table[CTRL] == stt.CTRL_OK).any():
        alertes.append(message("success", "Tous les CODE PLANTEUR LIVRAISON figurent dans les CODE PLANTEUR du registre."))
    alertes.append(message("success" if ind["statut"].startswith("OK") else "error", ind["statut"],
                           "" if ind["statut"].startswith("OK") else "Contrôle du suivi"))
    if ind["lots_hors_feuille"]:
        alertes.append(message("info", f"Lots absents de la feuille d'origine, ajoutés en fin : "
                                       f"{', '.join(ind['lots_hors_feuille'])}"))

    # ---------------------------------------------------------------- filtres
    obs_opts = ["(vide)", stt.OBS_ALERTE, stt.OBS_DEP, stt.OBS_SANS_EST, stt.OBS_AUCUNE, stt.OBS_INCOH, stt.OBS_HORS]
    obs, secs = multi(request, "obs"), multi(request, "section")
    q = request.GET.get("q", "").strip()
    filtre_reg = request.GET.get("ctrl", "Tous")
    lots_vus = [int(x) for x in multi(request, "lots") if x.isdigit() and 1 <= int(x) <= len(lots)]
    vue = table
    if obs:
        vue = vue[vue["OBSERVATION"].replace("", "(vide)").isin(obs)]
    if secs:
        vue = vue[vue["SECTION"].isin(secs)]
    if filtre_reg == "Conformes":
        vue = vue[vue[CTRL] == stt.CTRL_OK]
    elif filtre_reg == "À signaler":
        vue = vue[vue[CTRL].map(stt.est_signale).astype(bool)]
    if q:
        vue = vue[vue["CODE PLANTEUR"].str.contains(q, case=False, regex=False)
                  | vue["CODE PLANTEUR LIVRAISON"].str.contains(q, case=False, regex=False)
                  | vue["CODE PLANTATION (Livraison)"].str.contains(q, case=False, regex=False)
                  | vue["NOMS"].astype(str).str.contains(q, case=False, regex=False)]
    vue = vue.reset_index(drop=True)
    indices = lots_vus or list(range(1, len(lots) + 1))
    colonnes = list(stt.FLAT_BASE)
    if table["NOTE"].ne("").any():
        colonnes.append("NOTE")
    pos = colonnes.index("CODE PLANTEUR LIVRAISON") + 1
    colonnes[pos:pos] = [CTRL] + (["CODE REGISTRE SUGGÉRÉ"] if vue["CODE REGISTRE SUGGÉRÉ"].ne("").any() else [])
    for i in indices:
        colonnes += [stt.lot_col(i, lots[i - 1], s) for s in stt.SOUS_COLS]

    page_t = tableau(vue[["_cle"]], request, taille=TAILLE_PAGE_SUIVI)  # pagination seulement
    morceau = vue.iloc[page_t["debut"] - 1:page_t["fin"]] if len(vue) else vue
    formats = {"Sup. cacao (Ha)": 4, "Estimation (Kg)": 0, "Rendement (Kg/Ha)": 0, "LIV TOTAL 2025-2026 (Kg)": 0,
               "RESTE A LIVRER (Kg)": 0, "% LIV": "pct", "NBRE SACS TOTAL": 0}
    # en-tête sur deux lignes : « Chargement N · lot » au-dessus de Date / Poids / Sacs / N° BA ;
    # blocs de chargement alternés et séparés ; CODE PLANTEUR figé à gauche
    avec_lots = any(LOT_RE.match(c) for c in colonnes)
    classes_col, entete_haut, entete_bas = {}, [], []
    for c in colonnes:
        m = LOT_RE.match(c)
        if m:
            i, sous = int(m.group(1)), m.group(3)
            bloc = "bloc-a" if i % 2 else "bloc-b"
            classes_col[c] = bloc + (" debut-bloc" if sous == "DATE" else "")
            if not entete_haut or entete_haut[-1].get("lot") != i:
                entete_haut.append({"texte": f"Chargement {i} · {m.group(2)}", "colspan": 0, "rowspan": 1,
                                    "classe": f"groupe {bloc} debut-bloc", "lot": i})
            entete_haut[-1]["colspan"] += 1
            entete_bas.append({"texte": SOUS_LIBELLES[sous],
                               "classe": classes_col[c] + (" num" if sous in ("POIDS", "NBRE SACS") else "")})
        else:
            classes_col[c] = "fixe" if c == "CODE PLANTEUR" else ""
            num = c in formats and formats[c] != "pct"
            entete_haut.append({"texte": c, "colspan": 1, "rowspan": 2 if avec_lots else 1,
                                "classe": (classes_col[c] + (" num" if num else "")).strip()})
    lignes = []
    for k, (_, row) in enumerate(morceau.iterrows()):
        cellules = []
        for c in colonnes:
            v = row[c]
            m = COL_RE.match(c)
            if m:
                i = int(m.group(1))
                if m.group(3) == "NBRE SACS":
                    cellules.append({"saisie": f"s_{k}_{i}", "valeur": _texte_sacs(v), "num": True, "classe": classes_col[c],
                                     "libelle": f"{c} — {row['CODE PLANTEUR']}"})
                else:
                    cellules.append({"saisie": f"b_{k}_{i}", "classe": classes_col[c], "valeur": "" if v is None or (not isinstance(v, str) and pd.isna(v))
                                     else str(v), "libelle": f"{c} — {row['CODE PLANTEUR']}"})
                continue
            texte, num = _cellule(v, c, {**formats, **({c: 0} if c.endswith("· POIDS") else {})})
            if c.endswith("· POIDS") and (pd.isna(v) or v == 0):
                texte = ""  # rien livré dans ce chargement : case vide plutôt que « 0 » (affichage seulement)
            classe, jauge = "", None
            if c == "% LIV" and pd.notna(v):
                # jauge : vert sous le seuil d'alerte, orange du seuil à 100 %, rouge au-delà ; gris si rien de livré
                niveau = "rouge" if v > 1 else ("orange" if v >= stt.SEUIL else ("vert" if v > 0 else "nul"))
                classe = {"rouge": "statut-red", "orange": "statut-orange"}.get(niveau, "")
                texte = {"rouge": "✕ ", "orange": "⚠ "}.get(niveau, "") + texte
                jauge = {"largeur": f"{min(max(float(v), 0), 1) * 100:.1f}", "niveau": niveau}
            elif c == "OBSERVATION" and v in (stt.OBS_HORS, stt.OBS_INCOH):
                texte, classe = f"⚠ {v}", "obs-alerte"
            elif c == CTRL:
                if stt.est_signale(v):
                    texte, classe = f"✕ {v}", "ctrl-ko"
                elif v == stt.CTRL_OK:
                    texte, classe = "✓ OK", "statut-green"
            elif c in ("CODE PLANTATION (Livraison)", "CODE PLANTEUR LIVRAISON"):
                classe = "ctrl-ko" if c == "CODE PLANTEUR LIVRAISON" and stt.est_signale(row[CTRL]) else "livraison"
            cellules.append({"texte": texte, "num": num, "classe": f"{classe} {classes_col[c]}".strip(), "jauge": jauge})
        lignes.append({"k": k, "cle": row["_cle"], "cellules": cellules})

    taux = float(tot["% LIV"] or 0)
    valeur = round(taux * 100, 1)
    maxi = max(100, int(valeur // 10 + 1) * 10)
    couleur = CONFORME.couleur if valeur < stt.SEUIL * 100 else (A_VERIFIER.couleur if valeur <= 100 else ANOMALIE.couleur)
    jauge = {"texte": pct(taux), "largeur": f"{min(valeur / maxi * 100, 100):.1f}", "couleur": couleur,
             "seuil": f"{stt.SEUIL * 100 / maxi * 100:.1f}", "cent": f"{100 / maxi * 100:.1f}",
             "reste": f"{100 / maxi * 100 - stt.SEUIL * 100 / maxi * 100:.1f}", "maxi": maxi,
             "seuil_txt": pct(stt.SEUIL, 0)}
    garde = (f"les saisies sont enregistrées dans « {cas_traca.FICHIER_SAISIES.name} »." if cas_traca.saisies_sur_disque()
             else "les saisies sont gardées dans votre espace de travail : pour les conserver durablement, téléchargez "
                  "la feuille SUIVI TRACA (Excel), puis reprenez-la la fois suivante.")
    return render(request, "interface/suivi_traca.html", {
        "source": resume_source(src), "titre": titre, "explication": stt.EXPLICATION, "metriques": metriques,
        "totaux": totaux, "alertes": alertes, "ajoutes": ind["ajoutes"], "jauge": jauge, "ajouter": ajouter,
        "obs_opts": obs_opts, "obs": obs, "sections_toutes": sorted(s for s in table["SECTION"].unique() if s),
        "sections": secs, "q": q, "filtre_reg": filtre_reg, "filtres_reg": ["Tous", "Conformes", "À signaler"],
        "ordres": stt.ORDRES, "ordre": ordre,
        "lots_opts": [{"i": i, "libelle": f"Chargement {i} · {lot}", "coche": i in lots_vus}
                      for i, lot in enumerate(lots, start=1)],
        "colonnes": colonnes, "entete_haut": entete_haut, "entete_bas": entete_bas, "lignes": lignes, "page": page_t, "nb_lignes": fmt(len(vue)),
        "nb_chargements": len(indices), "garde": garde, "seuil": pct(stt.SEUIL, 0)})
