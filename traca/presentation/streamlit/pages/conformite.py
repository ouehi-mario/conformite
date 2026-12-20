"""Page : conformité du registre OCEAN aux référentiels Rainforest Alliance (RA) et Fairtrade (FT).

Les codes planteurs et plantations d'OCEAN sont recherchés dans les référentiels ; les fichiers
sources sont seulement lus. Logique : traca.domaine.conformite / traca.application.conformite."""

from datetime import date
from pathlib import Path

import streamlit as st

from traca.application import conformite as cas
from traca.domaine.conformite import (A_ABSENT, A_DOUBLON, A_FORMAT, A_REF_SEUL, A_SUSPECT, ABSENT,
                                      FORMAT_DIFFERENT, TROUVE)
from traca.presentation.streamlit import calculs
from traca.presentation.streamlit import habillage as hb
from traca.presentation.streamlit import ui
from traca.presentation.streamlit.feuilles import XLSX, choisir_fichier, pour_affichage
from traca.presentation.streamlit.format import fmt, pct

# Clés de session : le fichier Fairtrade est partagé avec la page « Registre Fairtrade ».
CLES = {"OCEAN": "conf_ocean", "RA": "conf_ra", "FT": "fairtrade"}
TITRES = {"OCEAN": "Registre OCEAN", "RA": "Référentiel RA", "FT": "Référentiel Fairtrade"}
AIDES = {"OCEAN": "Importez le registre OCEAN (onglets « Per farmer » et « Per farm »).",
         "RA": "Importez le registre RA (onglets « 1. l'exploitation agricole » et « 3. Unité agricole »).",
         "FT": "Importez le registre Fairtrade (onglets « Producteurs » et « Plantations »)."}
ORDRE_TYPES = [A_ABSENT, A_FORMAT, A_DOUBLON, A_SUSPECT, A_REF_SEUL]


calculer = calculs.conformite  # cache partagé avec la synthèse de la page d'accueil


st.caption("Chaque code planteur et plantation du registre OCEAN est recherché dans les référentiels RA et/ou "
           "Fairtrade (un seul suffit). Les codes sont comparés espaces et casse ignorés ; un code retrouvé seulement à un format "
           "près (tirets, zéros…) est une anomalie. Les fichiers sources ne sont jamais modifiés.")

choix = st.pills("Vérifications à faire", [v.nom for v in cas.VERIFICATIONS],
                 format_func=lambda n: cas.PAR_NOM[n].libelle, selection_mode="multi",
                 default=[v.nom for v in cas.VERIFICATIONS], key="conf_verifs")
if not choix:
    st.info("Choisissez au moins une vérification.", icon=":material/checklist:")
    st.stop()
choix = [v.nom for v in cas.VERIFICATIONS if v.nom in choix]  # ordre fixe

# ------------------------------------------------------------------ fichiers
# Registre OCEAN obligatoire ; RA et FT facultatifs : un seul référentiel suffit. Les vérifications
# d'un référentiel non chargé sont sautées.
besoins = cas.sources_necessaires(choix)
fichiers = []
for col, s in zip(st.columns(len(besoins)), besoins):
    with col:
        prec = f"_{CLES[s]}_local"
        if prec not in st.session_state and cas.FICHIERS_DEFAUT[s].exists():
            st.session_state[prec] = str(cas.FICHIERS_DEFAUT[s])  # fichier validé pour le contrôle
        choisi = choisir_fichier(CLES[s], TITRES[s], TITRES[s], cas.FICHIERS_DU_POSTE[s], AIDES[s],
                                 facultatif=s != "OCEAN")
        if choisi is not None:
            fichiers.append((s, *choisi))

charges = {s for s, _, _ in fichiers}
referentiels = [s for s in ("RA", "FT") if s in charges]
if not referentiels:
    st.info("Chargez au moins un référentiel : RA ou Fairtrade. Un seul suffit pour le contrôle.",
            icon=":material/upload_file:")
    st.stop()
sautees = [n for n in choix if cas.PAR_NOM[n].referentiel not in charges]
if sautees:
    st.caption("Sans " + " ni ".join(TITRES[s].replace("Référentiel ", "") for s in ("RA", "FT")
                                     if s in besoins and s not in charges)
               + " : vérification(s) non faite(s) — " + ", ".join(cas.PAR_NOM[n].libelle for n in sautees) + ".")
choix = [n for n in choix if n not in sautees]
if not choix:
    st.info("Aucune vérification choisie ne porte sur le référentiel chargé.", icon=":material/checklist:")
    st.stop()
suffixe = " ".join(referentiels)   # ex. « RA FT » ou « RA » : référentiels réellement contrôlés

try:
    res = calculer(tuple(fichiers), tuple(choix))
except (ValueError, KeyError) as exc:
    st.error(str(exc), title="Lecture impossible", icon=":material/error:")
    st.stop()

presence = [v for v in res.verifications if not v.nombres]
unites = next((v for v in res.verifications if v.nombres), None)

# ------------------------------------------------------------------ indicateurs
# Couleur selon la part de codes trouvés (seuils dans ui.py) : ✓ vert, ⚠ orange, ✕ rouge.
with st.container(horizontal=True):
    for v in presence:
        s = res.comparaisons[v.nom].synthese
        absents = s["Absents du référentiel"]
        couleur = ui.couleur_taux(1 - absents / max(s["Codes OCEAN distincts"], 1))
        st.metric(v.libelle, pct(s['Taux de conformité']), border=True,
                  delta=ui.etiquette(couleur, "aucun absent" if not absents else f"{fmt(absents)} absent(s)"),
                  delta_color=couleur, delta_arrow="off",
                  help=f"Taux de conformité : {fmt(s['Trouvés'])} code(s) OCEAN trouvé(s) sur "
                       f"{fmt(s['Codes OCEAN distincts'])}, dont {fmt(s['Trouvés à un format près'])} à un format "
                       f"près (à vérifier) · {fmt(s['Seulement dans le référentiel'])} seulement dans le référentiel")
    if res.ecarts_unites is not None:
        n_ecarts = len(res.ecarts_unites)
        st.metric("RA · écarts du nombre d'unités", f"{fmt(n_ecarts)} planteur(s)", border=True,
                  delta=ui.etiquette("green", "aucun écart") if not n_ecarts
                  else ui.etiquette("orange", "nombre de plantations différent"),
                  delta_color="green" if not n_ecarts else "orange", delta_arrow="off",
                  help="Planteurs dont le nombre de plantations OCEAN diffère du nombre d'unités du RA "
                       "(ce n'est pas un taux).")

# ------------------------------------------------------------------ verdict
# « Trouvé à un format près » compte comme trouvé : ce n'est pas un écart, mais il reste à vérifier.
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
if problemes:
    st.warning("  \n".join(problemes), title="Écarts entre OCEAN et les référentiels", icon=":material/rule:")
else:
    st.success("Tous les codes OCEAN contrôlés figurent dans les référentiels, sans doublon.",
               title="Registre conforme", icon=":material/verified:")
if a_verifier:
    st.info("  \n".join(a_verifier) + "  \nCes codes sont retrouvés à un format près (tiret, espace, zéro…) : ils "
            "comptent comme **trouvés** et restent dans le fichier propre. Vérifiez-les : onglet « À vérifier » de "
            "l'export des anomalies.", title="Trouvés à un format près : à vérifier", icon=":material/fact_check:")

if not res.synthese.empty:
    with st.container(key="carte-conf-synthese"):
        hb.entete_carte("Synthèse", "Une ligne par vérification · taux = codes trouvés (exactement ou à un format "
                                    "près, ceux-ci à vérifier) ÷ codes OCEAN distincts")
        PRINCIPALES = ["Statut", "Taux de conformité", "Codes OCEAN distincts", "Trouvés", "Absents du référentiel",
                       "Trouvés à un format près", "Seulement dans le référentiel"]
        toutes = st.toggle("Toutes les colonnes", key="conf_synthese_toutes",
                           help="Doublons, valeurs suspectes, lignes lues… (aussi dans le rapport Excel).")
        # Statut ligne par ligne (une barre de progression n'a qu'une couleur pour toute la colonne : elle reste
        # bleue, couleur de l'information ; le statut coloré, avec son icône, est dans la colonne « Statut »).
        vue = res.synthese.set_index("Vérification")
        statuts = [ui.statut_taux(t) for t in vue["Taux de conformité"]]
        vue.insert(0, "Statut", [f"{s.icone} {s.libelle}" for s in statuts])
        st.dataframe(
            vue.style.apply(lambda _: [f"color: {s.texte}; font-weight: 600" for s in statuts], subset=["Statut"]),
            alt="Synthèse des vérifications de conformité",
            column_order=None if toutes else [c for c in PRINCIPALES if c in vue.columns],
            column_config={"Taux de conformité": st.column_config.ProgressColumn(
                "Taux de conformité", format="percent", min_value=0.0, max_value=1.0, color="blue",
                help=f"✓ conforme à partir de {pct(ui.SEUIL_CONFORME, 0)} · ⚠ à vérifier à partir de "
                     f"{pct(ui.SEUIL_A_VERIFIER, 0)} · ✕ anomalie en dessous")})

# ------------------------------------------------------------------ détail
with st.container(key="carte-conf-detail"):
    hb.entete_carte("Détail des anomalies", "Valeurs telles qu'écrites dans les fichiers · « Lignes » = numéros de "
                                            "ligne dans Excel")
    for i, (onglet, v) in enumerate(zip(st.tabs([v.libelle for v in res.verifications]), res.verifications)):
        with onglet:
            st.caption(v.explication)
            if v.nombres:
                e = res.ecarts_unites
                if e.empty:
                    st.success("Chaque planteur a autant de plantations dans OCEAN que d'unités dans le RA.",
                               icon=":material/check_circle:")
                    continue
                sans = int((e["Plantations OCEAN"] == 0).sum())
                st.markdown(f"**{fmt(len(e))} planteur(s)** avec un écart, dont **{fmt(sans)}** sans aucune "
                            f"plantation dans OCEAN · {fmt(-e.loc[e['Écart'] < 0, 'Écart'].sum())} unité(s) du RA "
                            f"absentes d'OCEAN, {fmt(e.loc[e['Écart'] > 0, 'Écart'].sum())} plantation(s) OCEAN en plus.")
                st.dataframe(e, hide_index=True, height=420, alt=f"Écarts du nombre d'unités ({v.libelle})")
                continue
            comp = res.comparaisons[v.nom]
            a = comp.anomalies
            compte = a["Type d'anomalie"].value_counts()
            types = [t for t in ORDRE_TYPES if compte.get(t, 0)]
            if not types:
                st.success("Aucune anomalie.", icon=":material/check_circle:")
            else:
                garder = st.pills("Types d'anomalie", types, selection_mode="multi",
                                  default=[t for t in types if t != A_REF_SEUL] or types,
                                  format_func=lambda t, c=compte: f"{t} ({fmt(c[t])})", key=f"conf_types_{i}")
                vue = a[a["Type d'anomalie"].isin(garder or [])]
                st.dataframe(vue, hide_index=True, height=420, alt=f"Anomalies : {v.libelle}",
                             column_config={"Détail": st.column_config.TextColumn(width="large")})
                st.caption(f"{fmt(len(vue))} anomalie(s) affichée(s) sur {fmt(len(a))}")
            with st.expander(f"Statut des {fmt(len(comp.statuts))} codes OCEAN", icon=":material/list:"):
                statut = st.segmented_control("Statut", [TROUVE, FORMAT_DIFFERENT, ABSENT, "Tous"], default="Tous",
                                              required=True, key=f"conf_statut_{i}")
                st.dataframe(comp.statuts if statut == "Tous" else comp.statuts[comp.statuts["Statut"] == statut],
                             hide_index=True, height=360, alt=f"Statut des codes OCEAN : {v.libelle}")

# ------------------------------------------------------------------ livrables
if res.retraits is not None:
    nom_ocean, data_ocean = next((n, d) for s, n, d in fichiers if s == "OCEAN")
    nom_propre = f"{Path(nom_ocean).stem} - propre {suffixe}.xlsx"
    pl_retirees = res.plantations_detail if res.plantations_detail is not None else None
    with st.container(key="carte-conf-registre"):
        if len(res.retraits) or len(res.plantations_retirees):
            motifs = res.retraits["Motif du retrait"].value_counts()
            motifs_pl = pl_retirees["Motif du retrait"].value_counts() if pl_retirees is not None else {}
            detail = (f"{fmt(len(res.retraits))} planteur(s) retiré(s)"
                      + (" (" + ", ".join(f"{fmt(n)} : {m}" for m, n in motifs.items()) + ")" if len(motifs) else "")
                      + f" · {fmt(len(res.plantations_retirees))} plantation(s) retirée(s)"
                      + (" (" + ", ".join(f"{fmt(n)} : {m}" for m, n in motifs_pl.items()) + ")" if len(motifs_pl) else ""))
        else:
            detail = "Rien à retirer : tout le registre contrôlé est dans le référentiel"
        hb.entete_carte(f"Fichier propre (registre OCEAN dans le {' et/ou le '.join(referentiels)})",
                        detail + " · les codes trouvés à un format près sont gardés · chaque planteur gardé a au "
                                 "moins une plantation · le fichier d'origine n'est pas modifié")
        if len(res.retraits):
            with st.expander(f"Planteurs retirés ({fmt(len(res.retraits))})", icon=":material/playlist_remove:"):
                st.dataframe(pour_affichage(res.retraits), hide_index=True,
                             alt="Planteurs retirés du fichier propre")
        if pl_retirees is not None and len(pl_retirees):
            with st.expander(f"Plantations retirées ({fmt(len(pl_retirees))})", icon=":material/playlist_remove:"):
                st.dataframe(pour_affichage(pl_retirees), hide_index=True,
                             alt="Plantations retirées du fichier propre")

        with st.container(horizontal=True):
            st.download_button(
                "Télécharger le fichier propre (Excel)", lambda: cas.nouveau_registre(res, data_ocean),
                nom_propre, mime=XLSX, type="primary",
                icon=":material/cleaning_services:", on_click="ignore", key="conf_export_registre",
                help="Copie du registre OCEAN qui ne garde que les planteurs et plantations présents dans le "
                     "référentiel (exactement ou à un format près). Seuls les onglets « Per farm » et « Per farmer » "
                     "sont réécrits ; formules, filtre et mises en forme sont recalés.")
            if st.button("Compléter ce registre selon la référence", icon=":material/playlist_add:",
                         key="conf_vers_completion",
                         help="Ouvre la page « Compléter le registre » avec le fichier propre déjà chargé."):
                # passé à la page de complétion comme un fichier importé
                st.session_state["compl_registre_source"] = (nom_propre, cas.nouveau_registre(res, data_ocean))
                st.session_state["_compl_registre_importe"] = True
                st.switch_page("traca/presentation/streamlit/pages/completion.py")


n_anomalies = sum(len(res.comparaisons[v.nom].anomalies) for v in presence)
st.caption("Exports pour vérifier ou partager le contrôle :")
with st.container(horizontal=True):
    st.download_button(
        "Télécharger le rapport de conformité (Excel)", lambda: cas.exporter(res),
        f"Controle_OCEAN_{suffixe.replace(' ', '_')}_{date.today():%Y-%m-%d}.xlsx", mime=XLSX,
        icon=":material/download:", on_click="ignore", key="conf_export",
        help="Onglet Synthèse (avec les fichiers et colonnes comparés) et un onglet par vérification choisie, "
             "listant chaque anomalie avec les numéros de ligne Excel.")
    st.download_button(
        f"Télécharger les {fmt(n_anomalies)} anomalies (Excel)", lambda: cas.exporter_anomalies(res),
        f"Anomalies_OCEAN_{suffixe.replace(' ', '_')}_{date.today():%Y-%m-%d}.xlsx", mime=XLSX,
        icon=":material/report:", on_click="ignore", key="conf_export_anomalies",
        help="Résumé par vérification et par type, puis un onglet par type : À vérifier (trouvés à un format près), "
             "Absents, Doublons, Vides ou suspects, Seulement dans le référentiel"
             + (", et les écarts du nombre d'unités RA" if res.ecarts_unites is not None else "") + ".")
    if res.absents is not None and len(res.absents):
        refs = cas.refs_planteurs(res)
        st.download_button(
            f"Télécharger les {fmt(len(res.absents))} planteurs absents du {' et du '.join(refs)} (Excel)",
            lambda: cas.exporter_absents(res),
            f"Planteurs_absents_{'_'.join(refs)}_{date.today():%Y-%m-%d}.xlsx", mime=XLSX,
            icon=":material/person_off:", on_click="ignore", key="conf_export_absents",
            help=f"Planteurs d'OCEAN « Per farmer » absents {'à la fois ' if len(refs) > 1 else ''}du {' et du '.join(refs)} : colonnes "
                 "d'origine, ligne Excel et nombre de plantations dans OCEAN.")


with st.expander("Fichiers, onglets et colonnes comparés", icon=":material/description:"):
    st.dataframe(res.sources, hide_index=True, alt="Fichiers, onglets et colonnes lus pour le contrôle")
