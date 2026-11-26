
from django.urls import path
from . import views

app_name = "core"

urlpatterns = [
    path("<str:module>/", views.module_view, name="module"),
     path(
        "notifications/",
        views.liste_notifications,
        name="liste_notifications"
    ),

    path(
        "notifications/<int:notification_id>/lue/",
        views.marquer_notification_lue,
        name="marquer_notification_lue"
    ),

    path(
    "notifications/compteur/",
    views.compteur_notifications,
    name="notifications_count"
),
]
