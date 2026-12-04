from django.urls import path
from . import views

app_name = "courriers"

urlpatterns = [
    # Courriers
    path(
        "",
        views.liste_courriers,
        name="liste"
    ),

    path(
        "detail/<int:courrier_id>/",
        views.detail_courrier,
        name="detail"
    ),

    # Clôtures
    path(
        "clotures/",
        views.liste_clotures,
        name="clotures"
    ),

    # Archives
    path(
        "archives/",
        views.liste_archives,
        name="archives"
    ),

    # Transmissions
    path(
        "transmissions/",
        views.liste_transmissions,
        name="transmissions"
    ),

    # Historiques
    path(
        "historiques/",
        views.liste_historiques,
        name="historiques"
    ),

    # Pièces jointes
    path(
        "detail/<int:courrier_id>/pieces-jointes/",
        views.liste_pieces_jointes,
        name="pieces_jointes"
    ),

    path(
        "piece-jointe/<int:piece_id>/",
        views.ouvrir_piece_jointe,
        name="ouvrir_piece_jointe"
    ),
]