from django.urls import path
from . import views

app_name = "core"

urlpatterns = [

    # Modules
    path(
        "<str:module>/",
        views.module_view,
        name="module"
    ),

    # Demande de clôture
    path(
        "clotures/demander/",
        views.demander_cloture,
        name="demander_cloture"
    ),

    # Validation ou refus
    path(
        "clotures/<int:demande_id>/traiter/",
        views.traiter_demande_cloture,
        name="traiter_demande_cloture"
    ),

    # Notifications
    path(
        "notifications/<int:notification_id>/lue/",
        views.marquer_notification_lue,
        name="marquer_notification_lue"
    ),

    path(
        "notifications/compteur/",
        views.compteur_notifications,
        name="compteur_notifications"
    ),
]