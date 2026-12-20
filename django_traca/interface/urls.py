from django.urls import path

from . import vues_base, vues_livraisons, vues_referentiels, vues_registre

urlpatterns = [
    path("", vues_base.accueil, name="accueil"),
    path("fichiers/", vues_base.fichiers, name="fichiers"),
    path("actualiser/", vues_base.actualiser, name="actualiser"),
    path("gmr/", vues_referentiels.gmr, name="gmr"),
    path("fairtrade/", vues_referentiels.fairtrade, name="fairtrade"),
    path("conformite/", vues_registre.conformite, name="conformite"),
    path("rattachement/", vues_registre.rattachement, name="rattachement"),
    path("sans-parcelle/", vues_registre.sans_parcelle, name="sans_parcelle"),
    path("completion/", vues_registre.completion, name="completion"),
    path("registre/", vues_registre.registre, name="registre"),
    path("livraisons/", vues_livraisons.livraisons, name="livraisons"),
    path("controle-registre/", vues_livraisons.controle_registre, name="controle_registre"),
    path("suivi-traca/", vues_livraisons.suivi_traca, name="suivi_traca"),
]
