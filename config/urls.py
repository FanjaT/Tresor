
from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect
from django.contrib.auth import logout


# ==========================================
# PAGE D'ACCUEIL
# ==========================================

def accueil(request):
    # Fermer toute ancienne session
    logout(request)

    # Toujours afficher la page de connexion
    return redirect("accounts:login")


urlpatterns = [
    path("admin/", admin.site.urls),

    # Accueil : connexion obligatoire à chaque lancement
    path("", accueil, name="accueil"),

    # Authentification
    path("accounts/", include("accounts.urls", namespace="accounts")),

    # Tableau de bord
    path("dashboard/", include("dashboard.urls", namespace="dashboard")),

    # Modules OPTresor
    path("courriers/", include("courriers.urls", namespace="courriers")),
    path("modules/", include("core.urls", namespace="core")),
     
]
