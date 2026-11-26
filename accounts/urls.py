
from django.urls import path
from . import views


app_name = "accounts"


urlpatterns = [

    # ======================================
    # CONNEXION ET DECONNEXION
    # ======================================

    path(
        "login/",
        views.login_view,
        name="login"
    ),

    path(
        "logout/",
        views.logout_view,
        name="logout"
    ),

    # ======================================
    # GESTION DES UTILISATEURS
    # ======================================

    path(
        "users/",
        views.users_list,
        name="users_list"
    ),

    path(
        "users/create/",
        views.user_create,
        name="user_create"
    ),

    # ======================================
    # MODIFICATION D'UN UTILISATEUR
    # ======================================

    path(
        "users/<int:user_id>/edit/",
        views.user_update,
        name="user_update"
    ),

    # ======================================
    # ACTIVATION / DESACTIVATION
    # ======================================

    path(
        "users/<int:user_id>/toggle-active/",
        views.user_toggle_active,
        name="user_toggle_active"
    ),

]
