"""Pages du registre OCEAN : Conformité RA / FT, Rattacher les parcelles, Producteurs sans parcelle,
Compléter le registre, Registre. Mêmes règles que la version Streamlit (traca/application)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
from django.contrib import messages
from django.shortcuts import redirect, render

from traca.application import completion as cas_compl
from traca.application import conformite as cas_conf
from traca.application import rattachement as cas_rat
from traca.application import sans_parcelle as cas_sp
from traca.application import suivi as cas_suivi
from traca.domaine.conformite import (A_ABSENT, A_DOUBLON, A_FORMAT, A_REF_SEUL, A_SUSPECT, ABSENT,
                                      FORMAT_DIFFERENT, TROUVE)
from traca.domaine.entetes import canon
from traca.domaine.rattachement import TOLERANCE_GPS, TOLERANCE_HA
from traca.infrastructure.excel.conformite import exporter_tableaux

from . import calculs
from .affichage import (_cellule, alerte, barres, fichier, fmt, message, metrique, multi, onglets, pct,
                        statut_taux, tableau, SEUIL_A_VERIFIER, SEUIL_CONFORME)
from .commun import erreur, manque
from .espace import A_COMPLETER, espace_de

TITRES = {"OCEAN": "Registre OCEAN", "RA": "Référentiel RA", "FT": "Référentiel Fairtrade"}
ORDRE_TYPES = [A_ABSENT, A_FORMAT, A_DOUBLON, A_SUSPECT, A_REF_SEUL]


def _court(col: str, longueur: int = 40) -> str:
    """En-tête réduit à sa première ligne (le libellé complet reste en infobulle)."""
    c = str(col).strip().splitlines()[0].strip() if str(col).strip() else str(col)
    return c if len(c) <= longueur else c[:longueur - 1].rstrip() + "…"


# ================================================================== Conformité RA / FT
def conformite(request):
    esp = espace_de(request)
    toutes = [v.nom for v in cas_conf.VERIFICATIONS]
    if request.GET.get("choix"):
        choix = [n for n in toutes if n in request.GET.getlist("v")]
        esp.set("verifications", choix)
    else:
        choix = [n for n in toutes if n in (esp.get("verifications") or toutes)]
    manques = [] if esp.a("ocean") else ["le registre OCEAN"]
    if not (esp.a("ra") or esp.a("ft")):
        manques.append("au moins un référentiel : RA ou Fairtrade (un seul suffit)")
    if manques:
        return manque(request, manques, [
            "le taux de conformité du registre OCEAN par rapport aux référentiels RA et Fairtrade ;",
            "les codes absents, en doublon ou retrouvés à un format près (à vérifier) ;",
            "le fichier propre (seulement les planteurs et plantations des référentiels) et les rapports Excel."])
    verifs_ctx = [{"nom": v.nom, "libelle": v.libelle, "coche": v.nom in choix} for v in cas_conf.VERIFICATIONS]
    if not choix:
        return render(request, "interface/conformite.html", {"verifs": verifs_ctx, "vide": True})
    charges = {s for s, r in (("RA", "ra"), ("FT", "ft")) if esp.a(r)}
    sautees = [n for n in choix if cas_conf.PAR_NOM[n].referentiel not in charges]
    choix_faits = [n for n in choix if n not in sautees]
    if not choix_faits:
        return render(request, "interface/conformite.html", {"verifs": verifs_ctx, "vide": True,
                                                             "sautees": [cas_conf.PAR_NOM[n].libelle for n in sautees]})
    try:
        res, referentiels = calculs.conformite(esp, tuple(choix_faits))
    except (ValueError, KeyError) as exc:
        return erreur(request, "Lecture impossible", str(exc))
    suffixe = " ".join(referentiels)
    cle_propre = (esp.empreinte("ocean"), esp.empreinte("ra"), esp.empreinte("ft"), tuple(choix_faits))
    jour = f"{date.today():%Y-%m-%d}"
    nom_ocean = esp.nom("ocean")
    nom_propre_fichier = f"{Path(nom_ocean).stem} - propre {suffixe}.xlsx"

    # ---------------------------------------------------------------- actions
    quoi = request.GET.get("telecharger")
    if quoi == "propre" and res.retraits is not None:
        return fichier(calculs.memo("propre", *cle_propre,
                                    calcul=lambda: cas_conf.nouveau_registre(res, esp.octets("ocean"))),
                       nom_propre_fichier)
    if quoi == "rapport":
        return fichier(cas_conf.exporter(res), f"Controle_OCEAN_{suffixe.replace(' ', '_')}_{jour}.xlsx")
    if quoi == "anomalies":
        return fichier(cas_conf.exporter_anomalies(res), f"Anomalies_OCEAN_{suffixe.replace(' ', '_')}_{jour}.xlsx")
    if quoi == "absents" and res.absents is not None:
        refs = cas_conf.refs_planteurs(res)
        return fichier(cas_conf.exporter_absents(res), f"Planteurs_absents_{'_'.join(refs)}_{jour}.xlsx")
    if request.method == "POST" and request.POST.get("action") == "vers_completion" and res.retraits is not None:
        contenu = calculs.memo("propre", *cle_propre,
                               calcul=lambda: cas_conf.nouveau_registre(res, esp.octets("ocean")))
        esp.deposer(A_COMPLETER, nom_propre_fichier, contenu)
        messages.success(request, f"« {nom_propre_fichier} » est chargé comme registre à compléter.")
        return redirect("completion")

    presence = [v for v in res.verifications if not v.nombres]
    unites = next((v for v in res.verifications if v.nombres), None)

    # ---------------------------------------------------------------- indicateurs
    metriques = []
    for v in presence:
        s = res.comparaisons[v.nom].synthese
        absents = s["Absents du référentiel"]
        st = statut_taux(1 - absents / max(s["Codes OCEAN distincts"], 1))
        metriques.append(metrique(v.libelle, pct(s["Taux de conformité"]),
                                  "aucun absent" if not absents else f"{fmt(absents)} absent(s)", st.nom,
                                  f"Taux de conformité : {fmt(s['Trouvés'])} code(s) OCEAN trouvé(s) sur "
                                  f"{fmt(s['Codes OCEAN distincts'])}, dont {fmt(s['Trouvés à un format près'])} à un "
                                  f"format près (à vérifier) · {fmt(s['Seulement dans le référentiel'])} seulement dans "
                                  "le référentiel"))
    if res.ecarts_unites is not None:
        n = len(res.ecarts_unites)
        metriques.append(metrique("RA · écarts du nombre d'unités", f"{fmt(n)} planteur(s)",
                                  "aucun écart" if not n else "nombre de plantations différent",
                                  "green" if not n else "orange",
                                  "Planteurs dont le nombre de plantations OCEAN diffère du nombre d'unités du RA "
                                  "(ce n'est pas un taux)."))

    # ---------------------------------------------------------------- verdict
    problemes, a_verifier = [], []
    for v in presence:
        s = res.comparaisons[v.nom].synthese
        if s["Absents du référentiel"]:
            problemes.append(f"**{v.libelle}** : {fmt(s['Absents du référentiel'])} absent(s)")
        if s["Codes en doublon OCEAN"] + s["Codes en doublon référentiel"]:
            problemes.append(f"**{v.libelle}** : {fmt(s['Codes en doublon OCEAN'] + s['Codes en doublon référentiel'])} "
                             "code(s) en doublon")
        if s["Trouvés à un format près"]:
            a_verifier.append(f"**{v.libelle}** : {fmt(s['Trouvés à un format près'])} code(s)")
    if res.ecarts_unites is not None and len(res.ecarts_unites):
        problemes.append(f"**{unites.libelle}** : {fmt(len(res.ecarts_unites))} planteur(s) n'ont pas le même nombre "
                         "de plantations dans OCEAN et dans le RA")
    alertes = []
    if problemes:
        alertes.append(message("warning", "\n".join(problemes), "Écarts entre OCEAN et les référentiels"))
    else:
        alertes.append(message("success", "Tous les codes OCEAN contrôlés figurent dans les référentiels, sans doublon.",
                               "Registre conforme"))
    if a_verifier:
        alertes.append(message("info", "\n".join(a_verifier) + "\nCes codes sont retrouvés à un format près (tiret, "
                               "espace, zéro…) : ils comptent comme **trouvés** et restent dans le fichier propre. "
                               "Vérifiez-les : onglet « À vérifier » de l'export des anomalies.",
                               "Trouvés à un format près : à vérifier"))

    # ---------------------------------------------------------------- synthèse
    synthese = None
    if not res.synthese.empty:
        vue = res.synthese.set_index("Vérification")
        statuts = [statut_taux(t) for t in vue["Taux de conformité"]]
        vue.insert(0, "Statut", [f"{s.icone} {s.libelle}" for s in statuts])
        principales = ["Statut", "Taux de conformité", "Codes OCEAN distincts", "Trouvés", "Absents du référentiel",
                       "Trouvés à un format près", "Seulement dans le référentiel"]
        if not request.GET.get("toutes"):
            vue = vue[[c for c in principales if c in vue.columns]]
        par_statut = dict(zip(vue["Statut"], statuts))
        synthese = tableau(vue, taille=0, index="Vérification", formats={"Taux de conformité": "pct"},
                           styles=lambda l, c, v: f"statut-{par_statut[v].nom}" if c == "Statut" else "")

    # ---------------------------------------------------------------- détail
    i, liens = onglets(request, [v.libelle for v in res.verifications], "verif")
    v = res.verifications[i]
    detail = {"explication": v.explication}
    if v.nombres:
        e = res.ecarts_unites
        if e.empty:
            detail["ok"] = "Chaque planteur a autant de plantations dans OCEAN que d'unités dans le RA."
        else:
            sans = int((e["Plantations OCEAN"] == 0).sum())
            detail["resume"] = (f"**{fmt(len(e))} planteur(s)** avec un écart, dont **{fmt(sans)}** sans aucune "
                                f"plantation dans OCEAN · {fmt(-e.loc[e['Écart'] < 0, 'Écart'].sum())} unité(s) du RA "
                                f"absentes d'OCEAN, {fmt(e.loc[e['Écart'] > 0, 'Écart'].sum())} plantation(s) OCEAN en plus.")
            detail["table"] = tableau(e, request)
    else:
        comp = res.comparaisons[v.nom]
        a = comp.anomalies
        compte = a["Type d'anomalie"].value_counts()
        types = [t for t in ORDRE_TYPES if compte.get(t, 0)]
        if not types:
            detail["ok"] = "Aucune anomalie."
        else:
            garder = multi(request, "t") if request.GET.get("filtre_types") else (
                [t for t in types if t != A_REF_SEUL] or types)
            vue = a[a["Type d'anomalie"].isin(garder)]
            detail["types"] = [{"nom": t, "n": fmt(compte[t]), "coche": t in garder} for t in types]
            detail["table"] = tableau(vue, request)
            detail["resume_table"] = f"{fmt(len(vue))} anomalie(s) affichée(s) sur {fmt(len(a))}"
        statut = request.GET.get("statut", "Tous")
        statut = statut if statut in (TROUVE, FORMAT_DIFFERENT, ABSENT) else "Tous"
        detail["statuts_choix"] = [TROUVE, FORMAT_DIFFERENT, ABSENT, "Tous"]
        detail["statut"] = statut
        detail["nb_statuts"] = fmt(len(comp.statuts))
        detail["statuts"] = tableau(comp.statuts if statut == "Tous" else comp.statuts[comp.statuts["Statut"] == statut],
                                    request, param="p_s")

    # ---------------------------------------------------------------- livrables
    propre = None
    if res.retraits is not None:
        pl = res.plantations_detail
        if len(res.retraits) or len(res.plantations_retirees):
            motifs = res.retraits["Motif du retrait"].value_counts()
            motifs_pl = pl["Motif du retrait"].value_counts() if pl is not None else {}
            texte = (f"{fmt(len(res.retraits))} planteur(s) retiré(s)"
                     + (" (" + ", ".join(f"{fmt(n)} : {m}" for m, n in motifs.items()) + ")" if len(motifs) else "")
                     + f" · {fmt(len(res.plantations_retirees))} plantation(s) retirée(s)"
                     + (" (" + ", ".join(f"{fmt(n)} : {m}" for m, n in motifs_pl.items()) + ")" if len(motifs_pl) else ""))
        else:
            texte = "Rien à retirer : tout le registre contrôlé est dans le référentiel"
        propre = {"titre": f"Fichier propre (registre OCEAN dans le {' et/ou le '.join(referentiels)})", "texte": texte,
                  "retraits": tableau(res.retraits, request, param="p_r") if len(res.retraits) else None,
                  "nb_retraits": fmt(len(res.retraits)),
                  "plantations": tableau(pl, request, param="p_pl") if pl is not None and len(pl) else None,
                  "nb_plantations": fmt(len(pl)) if pl is not None else "0"}
    absents_lib = ""
    if res.absents is not None and len(res.absents):
        absents_lib = (f"Télécharger les {fmt(len(res.absents))} planteurs absents du "
                       f"{' et du '.join(cas_conf.refs_planteurs(res))} (Excel)")
    n_anomalies = sum(len(res.comparaisons[v.nom].anomalies) for v in presence)
    return render(request, "interface/conformite.html", {
        "verifs": verifs_ctx, "metriques": metriques, "alertes": alertes, "synthese": synthese,
        "toutes": bool(request.GET.get("toutes")), "onglets": liens, "verif_i": i, "detail": detail, "propre": propre,
        "n_anomalies": fmt(n_anomalies), "absents_lib": absents_lib, "sources": tableau(res.sources, taille=0),
        "sautees": [cas_conf.PAR_NOM[n].libelle for n in sautees],
        "seuils": f"✓ conforme à partir de {pct(SEUIL_CONFORME, 0)} · ⚠ à vérifier à partir de "
                  f"{pct(SEUIL_A_VERIFIER, 0)} · ✕ anomalie en dessous"})


# ================================================================== Rattacher les parcelles
COLONNES_RAT = ["Ligne OCEAN", "Motif", "Code plantation", "Planteur actuel", "Planteur proposé", "Superficie (ha)",
                "RA proposé · superficie", "RA proposé · GPS", "RA actuel · superficie", "RA actuel · GPS"]
VALEURS_RA = ["Unité RA", "RA · superficie", "RA · latitude", "RA · longitude"]
FORMATS_RAT = {"Ligne OCEAN": 0, "Superficie (ha)": 4, "RA · superficie": 4, "RA · latitude": 6, "RA · longitude": 6}


def _lignes_cochables(t: pd.DataFrame, colonnes: list[str], coche_r, coche_v=None, formats=None) -> list[dict]:
    """Lignes d'un tableau à cocher : {ligne, r, v, cellules}."""
    formats = formats or {}
    lignes = []
    r = list(coche_r) if not isinstance(coche_r, bool) else [coche_r] * len(t)
    v = list(coche_v) if coche_v is not None else [False] * len(t)
    for k, (_, row) in enumerate(t.iterrows()):
        cellules = []
        for c in colonnes:
            texte, num = _cellule(row[c], c, formats)
            cellules.append({"texte": texte, "num": num})
        lignes.append({"ligne": int(row["Ligne OCEAN"]), "r": bool(r[k]), "v": bool(v[k]), "cellules": cellules})
    return lignes


def rattachement(request):
    esp = espace_de(request)
    manques = [m for r, m in (("ocean", "le registre OCEAN"), ("ra", "le référentiel RA (superficie et GPS)"))
               if not esp.a(r)]
    if manques:
        return manque(request, manques, [
            "les parcelles de « Per farm » rangées sous un autre planteur que celui de leur code plantation ;",
            "la décision proposée (à rattacher, à vérifier) avec les preuves du RA (superficie, GPS) ;",
            "la copie du registre avec les parcelles rattachées, et la liste à vérifier sur le terrain."])
    try:
        an = calculs.memo("rattachement", esp.empreinte("ocean"), esp.empreinte("ra"),
                          calcul=lambda: cas_rat.analyser(esp.octets("ocean"), esp.octets("ra")))
    except (ValueError, KeyError) as exc:
        return erreur(request, "Lecture impossible", str(exc))
    t = an.parcelles
    auto, verif = t[t["Décision"] == cas_rat.RATTACHER], t[t["Décision"] == cas_rat.A_VERIFIER]
    metriques = [
        metrique("Parcelles dans « Per farm »", fmt(an.nb_parcelles)),
        metrique("Mal rattachées", fmt(len(t)), "aucune" if t.empty else "code plantation ≠ Farmer Code",
                 "green" if t.empty else "orange"),
        metrique("À rattacher", fmt(len(auto)), aide="Superficie et GPS du RA concordent avec le planteur du code "
                                                      "plantation, pas avec le planteur actuel."),
        metrique("À vérifier", fmt(len(verif)), "aucune" if verif.empty else "contrôle terrain",
                 "green" if verif.empty else "orange")]
    contexte = {"metriques": metriques, "vide": t.empty, "onglet_parcelles": an.onglet_parcelles,
                "onglet_planteurs": an.onglet_planteurs, "tol_ha": str(TOLERANCE_HA).replace(".", ","),
                "tol_gps": str(TOLERANCE_GPS).replace(".", ",")}
    if t.empty:
        return render(request, "interface/rattachement.html", contexte)

    lignes_auto = set(auto["Ligne OCEAN"].astype(int))
    lignes_verif = set(verif["Ligne OCEAN"].astype(int))
    remplacables = set(verif.loc[verif["_remplacable"], "Ligne OCEAN"].astype(int))
    possibles = set(t.loc[t["_rattachable"], "Ligne OCEAN"].astype(int))
    avertissements, recap = [], None
    if request.method == "POST":
        coches_r = {int(x) for x in request.POST.getlist("r") + request.POST.getlist("r2") if x.isdigit()}
        coches_v = {int(x) for x in request.POST.getlist("v") if x.isdigit()}
        choisies = sorted(coches_r & (lignes_auto | lignes_verif))
        v = sorted(coches_v & lignes_verif)
        hors = sorted(set(v) - remplacables)
        if hors:
            avertissements.append(f"{fmt(len(hors))} parcelle(s) cochée(s) « Remplacer par le RA » n'ont pas de valeur "
                                  "RA à reprendre (superficie et GPS déjà concordants, ou planteur absent du RA) : "
                                  "ignorées. Lignes : " + ", ".join(map(str, hors)) + ".")
        remplacees = [x for x in v if x not in hors]
        refusees = sorted(set(choisies) - possibles)
        if refusees:
            avertissements.append(f"{fmt(len(refusees))} parcelle(s) cochée(s) ne peuvent pas être rattachées : leur "
                                  "planteur n'est pas (une seule fois) dans « Per farmer ». Ajoutez-le d'abord au "
                                  "registre. Lignes : " + ", ".join(map(str, refusees)) + ".")
            choisies = [x for x in choisies if x in possibles]
        action = request.POST.get("action")
        fichier_rat = None
        if choisies or remplacees:
            try:
                fichier_rat, recap = calculs.memo(
                    "rattacher", esp.empreinte("ocean"), esp.empreinte("ra"), tuple(choisies), tuple(remplacees),
                    calcul=lambda: cas_rat.rattacher(esp.octets("ocean"), an, set(choisies), set(remplacees)))
            except ValueError as exc:
                avertissements.append(f"Rattachement impossible : {exc}")
        nom = Path(esp.nom("ocean")).stem
        if action == "registre":
            if fichier_rat is not None:
                return fichier(fichier_rat, f"{nom} - parcelles rattachées.xlsx")
            avertissements.append("Aucune parcelle cochée : rien à rattacher ni à remplacer.")
        elif action == "liste":
            liste = exporter_tableaux(None, [
                ("Parcelles mal rattachées", "Décision proposée pour chaque parcelle dont le code plantation désigne "
                 "un autre planteur que son Farmer Code (« Ligne OCEAN » = ligne Excel de Per farm).",
                 t[["Décision"] + COLONNES_RAT + VALEURS_RA].assign(**{
                     "Rattachée dans l'export": t["Ligne OCEAN"].isin(choisies).map({True: "oui", False: "non"}),
                     "Reprise du RA dans l'export": t["Ligne OCEAN"].isin(remplacees).map({True: "oui", False: "non"})})),
                ("Totaux Per farmer", "Totaux des planteurs qui gagnent ou perdent une parcelle, avant et après "
                 "rattachement.", recap if recap is not None else pd.DataFrame())])
            return fichier(liste, f"{nom} - parcelles mal rattachées.xlsx")
        coche_auto = [x in coches_r for x in auto["Ligne OCEAN"].astype(int)]
        coche_verif_r = [x in coches_r for x in verif["Ligne OCEAN"].astype(int)]
        coche_verif_v = [x in coches_v for x in verif["Ligne OCEAN"].astype(int)]
        contexte["selection"] = {"choisies": fmt(len(choisies)), "remplacees": fmt(len(remplacees))}
    else:
        coche_auto = True
        coche_verif_r = list(verif["_seulement_valeurs"] & verif["_rattachable"])
        coche_verif_v = list(verif["_remplacable"])
    contexte.update({
        "colonnes_auto": [_court(c) for c in COLONNES_RAT], "colonnes_verif": [_court(c) for c in COLONNES_RAT + VALEURS_RA],
        "auto": _lignes_cochables(auto, COLONNES_RAT, coche_auto, formats=FORMATS_RAT) if len(auto) else [],
        "verif": _lignes_cochables(verif, COLONNES_RAT + VALEURS_RA, coche_verif_r, coche_verif_v,
                                   FORMATS_RAT) if len(verif) else [],
        "n_rempl": fmt(int(verif["_remplacable"].sum())) if len(verif) else "0",
        "avertissements": avertissements,
        "recap": tableau(recap, taille=0) if recap is not None and len(recap) else None,
        "sans_parcelle_apres": fmt(int((recap["Parcelles après"] == 0).sum())) if recap is not None and len(recap)
        and "Parcelles après" in recap else ""})
    return render(request, "interface/rattachement.html", contexte)


# ================================================================== Producteurs sans parcelle
def sans_parcelle(request):
    esp = espace_de(request)
    if not esp.a("ocean"):
        return manque(request, ["le registre OCEAN"], [
            "les producteurs de « Per farmer » qui n'ont aucune parcelle dans « Per farm » ;",
            "les parcelles de « Per farm » dont le producteur n'est pas dans « Per farmer » ;",
            "la copie du registre sans les lignes que vous cochez."])
    try:
        an = calculs.memo("sans_parcelle", esp.empreinte("ocean"), calcul=lambda: cas_sp.analyser(esp.octets("ocean")))
    except (ValueError, KeyError) as exc:
        return erreur(request, "Lecture impossible", str(exc))
    sans, orph = an.planteurs, an.orphelines
    n_verif_pl = int((sans["Motif"] == cas_sp.A_VERIFIER).sum())
    n_verif_pa = int((orph["Motif"] == cas_sp.A_VERIFIER_PARCELLE).sum())

    def delta(n, n_verif, vide):
        if not n:
            return vide, "green"
        return f"{fmt(n - n_verif)} à retirer" + (f" · {fmt(n_verif)} à vérifier" if n_verif else ""), "orange"

    d1, s1 = delta(len(sans), n_verif_pl, "aucun")
    d2, s2 = delta(len(orph), n_verif_pa, "aucune")
    metriques = [metrique("Producteurs dans « Per farmer »", fmt(an.nb_planteurs)),
                 metrique("Parcelles dans « Per farm »", fmt(an.nb_parcelles)),
                 metrique("Producteurs sans parcelle", fmt(len(sans)), d1, s1),
                 metrique("Parcelles sans producteur", fmt(len(orph)), d2, s2)]
    avertissements = []
    if request.method == "POST":
        pl = {int(x) for x in request.POST.getlist("pl") if x.isdigit()} & set(sans["Ligne OCEAN"].astype(int))
        pa = {int(x) for x in request.POST.getlist("pa") if x.isdigit()} & set(orph["Ligne OCEAN"].astype(int))
        if not pl and not pa:
            avertissements.append("Aucune ligne cochée : rien à retirer.")
        else:
            try:
                contenu = calculs.memo("nettoye", esp.empreinte("ocean"), tuple(sorted(pl)), tuple(sorted(pa)),
                                       calcul=lambda: cas_sp.registre_nettoye(esp.octets("ocean"), an, pl, pa))
            except ValueError as exc:
                avertissements.append(f"Suppression impossible : {exc}")
            else:
                return fichier(contenu, f"{Path(esp.nom('ocean')).stem} - nettoyé.xlsx")
        coche_pl = [x in pl for x in sans["Ligne OCEAN"].astype(int)]
        coche_pa = [x in pa for x in orph["Ligne OCEAN"].astype(int)]
    else:
        coche_pl = list(sans["Motif"] == cas_sp.SANS_PARCELLE)
        coche_pa = list(orph["Motif"] == cas_sp.SANS_PRODUCTEUR)
    col_pl, col_pa = [str(c) for c in sans.columns], [str(c) for c in orph.columns]
    return render(request, "interface/sans_parcelle.html", {
        "metriques": metriques, "vide": sans.empty and orph.empty, "avertissements": avertissements,
        "onglet_planteurs": an.onglet_planteurs, "onglet_parcelles": an.onglet_parcelles,
        "n_verif_pl": fmt(n_verif_pl) if n_verif_pl else "", "n_verif_pa": fmt(n_verif_pa) if n_verif_pa else "",
        "col_pl_courts": [_court(c) for c in col_pl], "col_pa_courts": [_court(c) for c in col_pa],
        "sans": _lignes_cochables(sans, col_pl, coche_pl) if len(sans) else [],
        "orph": _lignes_cochables(orph, col_pa, coche_pa) if len(orph) else [],
        "nb_sans": fmt(len(sans)), "nb_orph": fmt(len(orph))})


# ================================================================== Compléter le registre
def completion(request):
    esp = espace_de(request)
    role_reg = A_COMPLETER if esp.a(A_COMPLETER) else "ocean"
    ref_defaut = cas_compl.REFERENCE_DEFAUT if cas_compl.REFERENCE_DEFAUT.exists() else None
    manques = [] if esp.a(role_reg) else ["le registre OCEAN à compléter"]
    if not esp.a("reference") and ref_defaut is None:
        manques.append("la référence du registre (REFERENCE_REGISTRE_OCEAN.xlsx)")
    if manques:
        return manque(request, manques, [
            "les colonnes de la référence absentes du registre, ajoutées à droite et remplies ;",
            "Aire, Rendement moyen et Estimation moyenne de « Per farm » repris du Fairtrade, sinon du RA ;",
            "le registre complété, ou un nouveau registre au format de la référence."])
    if esp.a("reference"):
        nom_ref, e_ref, lire_ref = esp.nom("reference"), esp.empreinte("reference"), lambda: esp.octets("reference")
    else:
        st = ref_defaut.stat()
        nom_ref, e_ref, lire_ref = ref_defaut.name, ("defaut", st.st_mtime_ns, st.st_size), ref_defaut.read_bytes
    remplacer = request.GET.get("remplacer", "1") != "0"
    nom_reg = esp.nom(role_reg)
    cle_c = (esp.empreinte(role_reg), e_ref, esp.empreinte("ft"), esp.empreinte("ra"), remplacer)

    def calcul():
        return cas_compl.completer(esp.octets(role_reg), lire_ref(), esp.octets("ft"), esp.octets("ra"),
                                   cas_compl.REMPLACEMENTS if remplacer else None)
    try:
        res = calculs.memo("completion", *cle_c, calcul=calcul)
    except (ValueError, KeyError) as exc:
        return erreur(request, "Complétion impossible", str(exc))

    def format_reference():
        return calculs.memo("format_reference", *cle_c, calcul=lambda: cas_compl.au_format_reference(
            res.fichier, lire_ref()))
    quoi = request.GET.get("telecharger")
    if quoi == "complete":
        return fichier(res.fichier, f"{Path(nom_reg).stem} - complété.xlsx")
    if quoi == "nouveau":
        return fichier(format_reference()[0], f"{Path(nom_reg).stem} - nouveau registre.xlsx")

    r = res.rapport
    ajoutees = r[r["Statut"].isin([cas_compl.AJOUTEE, cas_compl.REMPLIE])]
    remplacees = r[r["Statut"] == cas_compl.REMPLACEE]
    recalculees = r[r["Statut"] == cas_compl.RECALCULEE]
    presentes = r[r["Statut"].str.startswith("Déjà")]
    absents = r[r["Statut"].str.startswith("Onglet absent")]
    alertes = []
    if not esp.a("ft") and not esp.a("ra"):
        alertes.append(message("warning", "Aucun référentiel chargé : seules les colonnes de « Per farmer » déduites de "
                               "« Per farm » seront remplies ; Certification, coordonnées et remplacements FT/RA ne "
                               "seront pas faits."))
    if len(remplacees):
        alertes.append(message("info", "**Per farm** : " + " · ".join(
            f"{c} — {fmt(m)} valeur(s) remplacée(s) sur {fmt(n)}" for c, m, n in
            zip(remplacees["Colonne de la référence"], remplacees["Valeurs modifiées"], remplacees["Cellules remplies"]))
            + " (FT, sinon RA ; les autres étaient déjà identiques).", "Valeurs remplacées"))
    if len(recalculees):
        alertes.append(message("info", "**Per farmer** : " + " · ".join(
            f"{c} — {fmt(m)} valeur(s) recalculée(s) sur {fmt(n)}" for c, m, n in
            zip(recalculees["Colonne de la référence"], recalculees["Valeurs modifiées"],
                recalculees["Cellules remplies"])) + " (somme des valeurs remplacées de « Per farm »).",
            "Valeurs recalculées"))
    if ajoutees.empty and remplacees.empty:
        alertes.append(message("success", f"« {nom_reg} » contient déjà les {fmt(len(r))} colonnes de la référence : "
                               "rien à compléter.", "Registre déjà complet"))
    if len(ajoutees):
        par_onglet = ajoutees.groupby("Onglet", sort=False).size()
        n_remplies = int((ajoutees["Statut"] == cas_compl.REMPLIE).sum())
        alertes.append(message("info", f"**{fmt(len(ajoutees))} colonne(s) ajoutée(s) ou remplie(s)** "
                               f"({', '.join(f'{fmt(n)} dans « {o.strip()} »' for o, n in par_onglet.items())}) · "
                               + (f"dont {fmt(n_remplies)} présente(s) mais vide(s), remplie(s) en place · "
                                  if n_remplies else "")
                               + f"{fmt(len(presentes))} déjà présente(s), laissées telles quelles.",
                               "Colonnes à compléter"))
    if len(absents):
        alertes.append(message("warning", "Onglet(s) de la référence absent(s) du registre : "
                               f"{', '.join(sorted(set(absents['Onglet'])))} — non traité(s)."))
    metriques = [metrique("Colonnes de la référence", fmt(len(r))),
                 metrique("Déjà présentes", fmt(len(presentes) + len(remplacees) + len(recalculees)),
                          aide=f"dont {fmt(len(remplacees))} remplacée(s) et {fmt(len(recalculees))} recalculée(s)"),
                 metrique("Ajoutées ou remplies", fmt(len(ajoutees))),
                 metrique("Cellules remplies", fmt(ajoutees["Cellules remplies"].sum()),
                          aide=f"{fmt(ajoutees['Lignes sans valeur'].sum())} cellule(s) restée(s) vide(s)")]
    # rapport par onglet
    noms_onglets = list(dict.fromkeys(r["Onglet"]))
    i, liens = onglets(request, [o.strip() for o in noms_onglets])
    t = r[r["Onglet"] == noms_onglets[i]].drop(columns="Onglet") if noms_onglets else r
    if not t["Statut"].isin([cas_compl.AJOUTEE, cas_compl.REMPLIE, cas_compl.REMPLACEE, cas_compl.RECALCULEE]).any():
        t = t[["Colonne de la référence", "Statut"]]
    # aperçu
    apercu = None
    if len(ajoutees) or len(remplacees) or len(recalculees):
        modifies = pd.concat([ajoutees, remplacees, recalculees])
        onglets_mod = tuple(dict.fromkeys(modifies["Onglet"]))
        tables = calculs.memo("apercu", *cle_c, onglets_mod,
                              calcul=lambda: cas_compl.apercu(res.fichier, list(onglets_mod)))
        noms = list(tables)
        j, liens_ap = onglets(request, [n.strip() for n in noms], "apercu")
        nom = noms[j]
        tab = tables[nom]
        nouvelles = list(modifies.loc[modifies["Onglet"].str.strip() == nom.strip(), "Colonne de la référence"])
        voulues = {canon(c) for c in nouvelles} | {canon("Code Plantation")}
        garder = [c for c in tab.columns if c == tab.columns[0] or canon(c) in voulues]
        toutes = bool(request.GET.get("toutes"))
        apercu = {"onglets": liens_ap, "toutes": toutes,
                  "table": tableau(tab if toutes else tab[garder], request, param="p_ap", index="Ligne")}
    bilan, erreur_format = None, ""
    try:
        bilan = tableau(format_reference()[1], taille=0)
    except (ValueError, KeyError) as exc:
        erreur_format = str(exc)
    return render(request, "interface/completion.html", {
        "nom_reg": nom_reg, "role_reg": role_reg, "nom_ref": nom_ref, "nom_ft": esp.nom("ft"), "nom_ra": esp.nom("ra"),
        "remplacer": remplacer, "alertes": alertes, "metriques": metriques,
        "a_telecharger": bool(len(ajoutees) or len(remplacees)), "onglets": liens, "rapport": tableau(t, taille=0),
        "apercu": apercu, "bilan": bilan, "erreur_format": erreur_format})


# ================================================================== Registre
def registre(request):
    esp = espace_de(request)
    try:
        src = calculs.source(esp, livraisons_requises=False)
    except calculs.Manque as m:
        return manque(request, m.manques, [
            "les planteurs du registre OCEAN : surfaces, estimations, sections, genre ;",
            "les contrôles de saisie de chaque ligne ;",
            "ce que chacun a livré, si des fichiers de livraison sont chargés."])
    except Exception as exc:  # noqa: BLE001
        return erreur(request, "Lecture impossible", str(exc))
    df = calculs.memo("registre_controle", src.cle, calcul=lambda: cas_suivi.registre_controle(src.reg, src.liv))
    est_max = df["Estimation  Maximum (Kg)"]
    metriques = [
        metrique("Planteurs", fmt(len(df))),
        metrique("Surface totale (ha)", fmt(df["Aire total (ha)"].sum(), 2)),
        metrique("Hommes / Femmes", f"{(df['Genre'] == 'M').sum()} / {(df['Genre'] == 'F').sum()}"),
        metrique("Sections", fmt(df["Section harmonisée"].replace("", pd.NA).nunique()),
                 aide=f"{df['Section'].nunique()} écritures différentes avant harmonisation."),
        metrique("Estimation max (t)", fmt(est_max.sum() / 1000) if est_max.notna().any() else "—",
                 None if est_max.notna().any() else "pas de colonne « Estimation Maximum »",
                 aide="Surface × rendement maximum (600 kg/ha), lu dans la colonne « Estimation Maximum » du registre."),
        metrique("Estimation registre (t)", fmt(df["Estimation (Kg)"].sum() / 1000),
                 aide="Colonne « Estimation (Kg) » : surface × rendement moyen."),
        alerte("Lignes à contrôler", int((df["Contrôle"] != "").sum()), ok="aucune",
               aide="Cochez « Seulement les lignes à contrôler » ci-dessous pour les afficher.")]
    sections_toutes = sorted(s for s in df["Section harmonisée"].unique() if s)
    sections, genres = multi(request, "section"), multi(request, "genre")
    livraison, controle = request.GET.get("livraison", ""), bool(request.GET.get("controle"))
    q = request.GET.get("q", "").strip()
    vue = df
    if sections:
        vue = vue[vue["Section harmonisée"].isin(sections)]
    if genres:
        vue = vue[vue["Genre"].isin(genres)]
    if livraison == "oui":
        vue = vue[vue["Livré (kg)"] > 0]
    elif livraison == "non":
        vue = vue[vue["Livré (kg)"] == 0]
    if controle:
        vue = vue[vue["Contrôle"] != ""]
    if q:
        vue = vue[vue["Code planteur"].str.contains(q, case=False, regex=False)
                  | vue["Producteur"].fillna("").str.contains(q, case=False, regex=False)]
    if request.GET.get("telecharger"):
        return fichier(cas_suivi.exporter_registre(vue), "Registre.xlsx")
    affichage = vue.assign(Section=[s if str(s) != str(s).strip() or str(s).upper() != h else ""
                                    for s, h in zip(vue["Section"].fillna(""), vue["Section harmonisée"])])
    affichage = affichage.rename(columns={"Section": "Section d'origine", "production_est_max": "Production estimée max (kg)",
                                          "Aire total (ha)": "Superficie totale (ha)"})
    formats = {"Superficie totale (ha)": 4, "Production estimée max (kg)": 0, "Rendement moyen (kg/ha)": 0,
               "Estimation (Kg)": 0, "Rendement Maximum (Kg/Ha)": 0, "Estimation  Maximum (Kg)": 0, "Livré (kg)": 0}
    par_section = (vue.groupby("Section harmonisée")
                   .agg(Planteurs=("Code planteur", "count"), Surface_ha=("Aire total (ha)", "sum"),
                        Femmes=("Genre", lambda s: int((s == "F").sum())),
                        Estimation_max_kg=("Estimation  Maximum (Kg)", "sum"),
                        Écritures=("Section", lambda s: " | ".join(sorted(set(s.dropna().astype(str))))))
                   .reset_index().rename(columns={"Section harmonisée": "Section"})
                   .sort_values("Planteurs", ascending=False))
    return render(request, "interface/registre.html", {
        "source": src, "metriques": metriques, "sections_toutes": sections_toutes, "sections": sections,
        "genres": genres, "livraison": livraison, "controle": controle, "q": q,
        "table": tableau(affichage, request, formats=formats),
        "resume": f"{fmt(len(vue))} planteur(s) · {fmt(vue['Aire total (ha)'].sum(), 2)} ha · "
                  f"{fmt(vue['Estimation  Maximum (Kg)'].sum())} kg d'estimation max",
        "barres": barres(par_section.head(25), "Section", "Planteurs"),
        "par_section": tableau(par_section.rename(columns={"Surface_ha": "Surface (ha)",
                                                           "Estimation_max_kg": "Estimation max (kg)",
                                                           "Écritures": "Écritures trouvées dans le registre"}),
                               taille=0, formats={"Surface (ha)": 2, "Estimation max (kg)": 0})})

