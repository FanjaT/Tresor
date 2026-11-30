from django.urls import path
from . import views

app_name = "courriers"

urlpatterns = [
    path("", views.liste_courriers, name="liste"),

    path(
        "detail/<int:courrier_id>/",
        views.detail_courrier,
        name="detail"
    ),

    path(
        "clotures/",
        views.liste_clotures,
        name="clotures"
    ),

    path(
        "archives/",
        views.liste_archives,
        name="archives"
    ),

    path(
        "transmissions/",
        views.liste_transmissions,
        name="transmissions"
    ),

    path(
        "historiques/",
        views.liste_historiques,
        name="historiques"
    ),
]