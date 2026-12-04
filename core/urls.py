
from django.urls import path
from . import views

app_name = "core"

urlpatterns = [

    # =====================================================
    # DEMANDES DE CLOTURE
    # =====================================================

    path(
        "clotures/demander/",
        views.demander_cloture,
        name="demander_cloture"
    ),

    path(
        "clotures/<int:demande_id>/traiter/",
        views.traiter_demande_cloture,
        name="traiter_demande_cloture"
    ),

    # =====================================================
    # NOTIFICATIONS
    # =====================================================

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

    # =====================================================
    # ARCHIVES
    # =====================================================

    path(
    "archives/",
    views.liste_archives,
    name="archives"
),

path(
    "archives/<int:id>/voir/",
    views.voir_archive,
    name="voir_archive"
),

path(
    "archives/<int:id>/restaurer/",
    views.restaurer_archive,
    name="restaurer_archive"
),

path(
    "archives/<int:id>/supprimer/",
    views.supprimer_archive,
    name="supprimer_archive"
),


    # =====================================================
    # TRANSMISSIONS
    # =====================================================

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

    # =====================================================
    # ANCIENNES ROUTES COMPATIBLES
    # =====================================================

    path(
        "notifications/",
        views.liste_notifications,
        name="liste_notifications"
    ),

    path(
        "transmissions/",
        views.liste_transmissions,
        name="liste_transmissions"
    ),

    # =====================================================
    # MODULES DYNAMIQUES
    # TOUJOURS A LA FIN
    # =====================================================

    path(
        "<str:module>/",
        views.module_view,
        name="module"
    ),
]
