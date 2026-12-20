"""Pages Accueil et Fichiers de la campagne."""

from __future__ import annotations

import pandas as pd
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from traca.application import conformite as cas_conf
from traca.application import sources
from traca.domaine import suivi_traca as stt
from traca.domaine.controle_registre import HORS_REGISTRE

from . import calculs
from .affichage import etiquette, fmt, metrique, pct, statut_taux
from .espace import (MODE_FICHIERS, MODE_OCEANTRACE, ROLES, FichierRefuse, espace_de, fichiers_du_poste,
                     nom_propre)


def _retour(request, defaut: str = "fichiers"):
    """Revient à la page d'où vient le formulaire (adresse de ce site seulement)."""
    cible = request.POST.get("retour") or ""
    if cible and url_has_allowed_host_and_scheme(cible, allowed_hosts={request.get_host()}):
        return redirect(cible)
    return redirect(reverse(defaut))


def _lire_import(request, f) -> tuple[str, bytes] | None:
    if f.size > settings.TRACA_TAILLE_MAX:
        messages.error(request, f"« {nom_propre(f.name)} » dépasse 50 Mo.")
        return None
    return f.name, f.read()


# ------------------------------------------------------------------ Fichiers de la campagne
def fichiers(request):
    esp = espace_de(request)
    if request.method == "POST":
        action, role = request.POST.get("action"), request.POST.get("role", "")
        try:
            if action == "deposer" and role in ROLES and request.FILES.get("fichier"):
                lu = _lire_import(request, request.FILES["fichier"])
                if lu:
                    esp.deposer(role, *lu)
                    messages.success(request, f"{ROLES[role][0]} : « {esp.nom(role)} » chargé.")
            elif action == "local" and role in ROLES:
                locaux = fichiers_du_poste(role)
                try:
                    chemin = locaux[int(request.POST.get("index", ""))]
                except (ValueError, IndexError):
                    messages.error(request, "Fichier introuvable sur le poste.")
                else:
                    esp.deposer(role, chemin.name, chemin.read_bytes())  # copie : le fichier du poste n'est pas modifié
                    messages.success(request, f"{ROLES[role][0]} : « {chemin.name} » chargé depuis le poste.")
            elif action == "oublier" and (role in ROLES or role == "a_completer"):
                esp.oublier(role)
                messages.info(request, "Fichier retiré de la session (le fichier d'origine n'est pas touché).")
            elif action == "livraisons":
                ajoutes, ignores = 0, []
                for f in request.FILES.getlist("fichiers"):
                    lu = _lire_import(request, f)
                    if not lu:
                        continue
                    nom, data = lu
                    esp_verif = nom_propre(nom)
                    if sources.est_un_registre(data):  # un registre déposé avec les livraisons
                        if not esp.a("ocean"):
                            esp.deposer("ocean", nom, data)
                            messages.info(request, f"« {esp_verif} » est un registre, pas un fichier de livraison : "
                                                   "il est utilisé comme registre OCEAN.")
                        else:
                            ignores.append(esp_verif)
                        continue
                    esp.ajouter_livraison(nom, data)
                    ajoutes += 1
                if ajoutes:
                    messages.success(request, f"{ajoutes} fichier(s) de livraison ajouté(s).")
                if ignores:
                    messages.warning(request, "Ignoré(s) car ce sont des registres et non des livraisons : "
                                              + ", ".join(ignores))
            elif action == "retirer_livraisons":
                esp.retirer_livraisons()
                messages.info(request, "Fichiers de livraison retirés de la session.")
            elif action == "mode":
                esp.mode = request.POST.get("mode", MODE_FICHIERS)
            elif action == "feuille" and esp.a("ocean"):
                feuille = request.POST.get("feuille", "")
                if feuille in calculs.feuilles(esp, "ocean"):
                    esp.choisir_feuille(feuille)
        except FichierRefuse as exc:
            messages.error(request, str(exc))
        except Exception as exc:  # noqa: BLE001 - classeur abîmé : message clair plutôt qu'une page d'erreur
            messages.error(request, f"Lecture impossible : {exc}")
        return _retour(request)

    cartes = {}
    for role, (titre, attendu, _) in ROLES.items():
        icone, utilise = _INFOS_ROLES[role]
        locaux = fichiers_du_poste(role)
        cartes[role] = {"role": role, "titre": titre.replace(" (facultatif)", ""), "attendu": attendu, "icone": icone,
                        "utilise": utilise, "nom": esp.nom(role),
                        "taille": fmt(esp.taille(role) / 1024) + " Ko" if esp.a(role) else "",
                        "locaux": [{"index": i, "choisi": p.name == esp.nom(role),
                                    "nom": p.name + (f" (dossier {p.parent.name})"
                                                     if [q.name for q in locaux].count(p.name) > 1 else "")}
                                   for i, p in enumerate(locaux)]}
    feuilles, feuille = [], None
    if esp.a("ocean"):
        try:
            feuilles, feuille = calculs.feuilles(esp, "ocean"), calculs.feuille_registre(esp)
        except Exception as exc:  # noqa: BLE001
            messages.error(request, f"Registre OCEAN illisible : {exc}")
    livraisons = esp.livraisons_noms()
    # fichiers indispensables selon la source choisie (pour l'avancement en haut de page)
    if esp.mode == MODE_OCEANTRACE:
        requis = [("Classeur OceanTrace", esp.a("oceantrace"))]
    else:
        requis = [("Registre OCEAN", esp.a("ocean")), ("Fichiers de livraison", bool(livraisons))]
    requis += [("Référentiel RA", esp.a("ra")), ("Référentiel Fairtrade", esp.a("ft"))]
    return render(request, "interface/fichiers.html", {
        "cartes": cartes, "livraisons": livraisons, "mode": esp.mode,
        "MODE_FICHIERS": MODE_FICHIERS, "MODE_OCEANTRACE": MODE_OCEANTRACE,
        "feuilles": feuilles, "feuille": feuille, "a_completer": esp.nom("a_completer"),
        "poste_local": sources.poste_local(), "requis": [{"libelle": l, "ok": ok} for l, ok in requis],
        "nb_requis_ok": sum(ok for _, ok in requis), "nb_requis": len(requis)})


# Icône et pages qui utilisent chaque fichier (page « Fichiers de la campagne »)
_INFOS_ROLES = {
    "ocean": ("registre", "Conformité, Rattacher les parcelles, Compléter le registre, Registre, Livraisons, SUIVI TRACA"),
    "ra": ("gmr", "Registre RA (GMR), Conformité RA / FT"),
    "ft": ("fairtrade", "Registre Fairtrade, Conformité RA / FT"),
    "reference": ("completion", "Compléter le registre (sinon, REFERENCE_REGISTRE_OCEAN.xlsx du dossier de l'application)"),
    "oceantrace": ("suivi_traca", "Registre, Livraisons, Contrôle registre et SUIVI TRACA, à la place des fichiers sources"),
}

@require_POST
def actualiser(request):
    """Refait les calculs (vide la mémoire des calculs) ; les fichiers restent chargés."""
    calculs.vider()
    messages.info(request, "Calculs refaits à partir des fichiers chargés.")
    return _retour(request, "accueil")


# ------------------------------------------------------------------ Accueil
def _indicateurs(src) -> list[dict]:
    """Les 5 chiffres du haut du tableau de bord (registre et livraisons chargés)."""
    reg, liv = src.reg, src.liv
    plantations = pd.to_numeric(reg["nb_plantations"], errors="coerce").sum() if "nb_plantations" in reg else 0
    ont_livre = liv.loc[liv["farm_id"].astype(str) != "", "farm_id"].nunique() if len(liv) else 0
    kpis = [
        metrique("Producteurs au registre", fmt(reg["code"].nunique()) if len(reg) else "—", icone="registre",
                 accent="green", aide="Codes planteur distincts du registre OCEAN."),
        metrique("Plantations au registre", fmt(plantations) if len(reg) else "—", icone="plante", accent="teal",
                 aide="Somme de la colonne « #plantations » du registre."),
        metrique("Plantations ayant livré", fmt(ont_livre) if len(liv) else "—", icone="livraisons", accent="blue",
                 aide="Codes plantation distincts dans les fichiers de livraison."),
        metrique("Kg livrés", fmt(liv["poids"].sum()) if len(liv) else "—", icone="poids", accent="orange",
                 aide="Poids total des fichiers de livraison."),
    ]
    return kpis


def accueil(request):
    esp = espace_de(request)
    fichiers_charges = []
    for role, libelle in (("ocean", "Registre OCEAN"), ("ra", "Référentiel RA"), ("ft", "Référentiel Fairtrade")):
        n = None
        if esp.a(role):
            try:
                n = calculs.nb_lignes(esp, role)
            except Exception:  # noqa: BLE001
                n = None
        fichiers_charges.append({"libelle": libelle, "nom": esp.nom(role), "lignes": fmt(n) if n is not None else ""})
    src, erreur_src = None, ""
    try:
        src = calculs.source(esp, registre_requis=False, livraisons_requises=False)
    except calculs.Manque:
        pass
    except Exception as exc:  # noqa: BLE001
        erreur_src = str(exc)
    a_livraisons = src is not None and len(src.liv) > 0
    a_registre = src is not None and len(src.reg) > 0
    fichiers_charges.append({"libelle": "Livraisons", "nom": (src.livraisons_nom or "fichiers de livraison")
                             if a_livraisons else "", "lignes": fmt(len(src.liv)) if a_livraisons else ""})

    # chiffres du haut
    kpis = _indicateurs(src) if src is not None else []
    hors, taux, derniers = None, None, []
    if a_registre and a_livraisons:
        controle = calculs.controle_livreurs(src)
        hors = controle[controle["Au registre"] == HORS_REGISTRE]
        kpis.append(metrique("Livreurs hors registre", fmt(len(hors)), "à contrôler" if len(hors) else "aucun",
                             "red" if len(hors) else "green", "Producteurs ayant livré sans être dans le registre.",
                             icone="interdit", accent="red" if len(hors) else "green"))
        lv = calculs.livre_vs_estimation(src)
        n = lv["alerte"]
        taux = {"taux": pct(lv["taux"]), "p": f"{min(max(float(lv['taux'] or 0), 0), 1) * 100:.1f}",
                "attendu": fmt(lv["estimation"]), "livre": fmt(lv["livre"]),
                "couleur": "var(--rouge)" if lv["depasse"] else ("var(--orange)" if n else "var(--vert)"),
                "alerte": (f"{fmt(n)} planteur(s) ≥ {pct(stt.SEUIL, 0)} de leur estimation"
                           + (f", dont {fmt(lv['depasse'])} au-delà de 100 %" if lv["depasse"] else "")) if n else ""}
    elif kpis:
        kpis.append(metrique("Livreurs hors registre", "—", icone="interdit", accent="gray",
                             aide="Calculé quand le registre et les livraisons sont chargés."))
    if a_livraisons:
        d = src.liv
        lots = (d.groupby("lot", dropna=False).agg(date=("date", "max"), poids=("poids", "sum"), n=("poids", "size"))
                .sort_values("date", ascending=False, na_position="last").head(6))
        for lot, r in lots.iterrows():
            derniers.append({"lot": str(lot) if str(lot).strip() else "Sans lot",
                             "date": f"{r['date']:%d/%m/%Y}" if pd.notna(r["date"]) else "date inconnue",
                             "poids": fmt(r["poids"]), "lignes": fmt(r["n"])})
    hors_liste = []
    if hors is not None and len(hors):
        h = hors.sort_values("Poids livré (kg)", ascending=False) if "Poids livré (kg)" in hors else hors
        for _, r in h.head(5).iterrows():
            hors_liste.append({"code": r.get("Farmer_ID", ""), "poids": fmt(r.get("Poids livré (kg)", 0))})

    # conformité (registre OCEAN + au moins un référentiel)
    conformite, conf_erreur = [], ""
    if esp.a("ocean") and (esp.a("ra") or esp.a("ft")):
        try:
            choisies = esp.get("verifications") or [v.nom for v in cas_conf.VERIFICATIONS]
            res, _ = calculs.conformite(esp, tuple(n for n in (v.nom for v in cas_conf.VERIFICATIONS) if n in choisies))
            conf = cas_conf.planteurs_conformes(res)
            if conf.total:
                t = conf.conformes / conf.total
                s = statut_taux(t)
                m = metrique("Planteurs conformes", f"{fmt(conf.conformes)} / {fmt(conf.total)}", pct(t), s.nom,
                             "Planteurs OCEAN trouvés dans tous les référentiels contrôlés (exactement ou à un format près).",
                             icone="conformite", accent=s.nom)
                m["note"] = " · ".join(f"{r} : {fmt(n)} / {fmt(tt)}" for r, (n, tt) in conf.par_referentiel.items())
                conformite.append(m)
                n = conf.a_verifier
                conformite.append(metrique("Codes à vérifier", fmt(n), "trouvés à un format près" if n else "aucun",
                                           "orange" if n else "green",
                                           "Codes retrouvés seulement à un format près (tiret, zéro, « P1 » / « P ») : "
                                           "gardés, mais à vérifier.", icone="alerte" if n else "ok",
                                           accent="orange" if n else "green"))
        except (ValueError, KeyError) as exc:
            conf_erreur = f"Contrôle impossible : {exc}"

    actions = [("fichiers", "Fichiers de la campagne", "Étape 0"), ("conformite", "Conformité RA / FT", "Étape 2"),
               ("rattachement", "Rattacher les parcelles", "Étape 2"), ("completion", "Compléter le registre", "Étape 2"),
               ("livraisons", "Livraisons", "Étape 3"), ("controle_registre", "Contrôle registre", "Étape 3"),
               ("suivi_traca", "SUIVI TRACA", "Étape 3"), ("gmr", "Registre RA (GMR)", "Étape 1")]
    return render(request, "interface/accueil.html", {
        "fichiers_charges": fichiers_charges, "erreur_src": erreur_src, "kpis": kpis, "taux": taux,
        "hors_liste": hors_liste, "nb_hors": len(hors) if hors is not None else None, "derniers": derniers,
        "conformite": conformite, "conf_erreur": conf_erreur, "a_registre": a_registre,
        "a_livraisons": a_livraisons, "a_referentiel": esp.a("ra") or esp.a("ft"),
        "actions": [{"url": u, "libelle": lib, "etape": e} for u, lib, e in actions],
        "reperes_couleurs": [etiquette("green", "conforme"), etiquette("orange", "à vérifier"),
                             etiquette("red", "anomalie"), etiquette("blue", "information")]})