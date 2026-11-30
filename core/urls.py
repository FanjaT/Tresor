
from django.urls import path
from . import views

app_name = "core"

urlpatterns = [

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

    path(
        "notifications/<int:notification_id>/supprimer/",
        views.supprimer_notification,
        name="supprimer_notification"
    ),

    # Archives
    path(
        "archives/",
        views.liste_archives,
        name="archives"
    ),

    # Transmissions
    path(
        "transmissions/<int:id>/supprimer/",
        views.supprimer_transmission,
        name="supprimer_transmission"
    ),

    path(
        "transmissions/<int:id>/modifier/",
        views.modifier_transmission,
        name="modifier_transmission"
    ),

    # Modules (toujours à la fin)
    path(
        "<str:module>/",
        views.module_view,
        name="module"
    ),
]
