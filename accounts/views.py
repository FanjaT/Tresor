
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User
from django.contrib.auth import logout
from django.contrib.auth.views import LoginView
from django.contrib import messages

from django.shortcuts import render, redirect
from django.views.decorators.http import require_POST
from django.urls import reverse

from .forms import UserCreateForm, UserUpdateForm
from .models import UserProfile


# ==========================================
# CONNEXION
# ==========================================

class OPTresorLoginView(LoginView):

    template_name = "accounts/login.html"

    # Autoriser l'affichage de la connexion
    # même si une ancienne session existe
    redirect_authenticated_user = False

    def get_success_url(self):
        return reverse("dashboard:index")


def login_view(request):
    return OPTresorLoginView.as_view()(request)


# ==========================================
# DECONNEXION
# ==========================================

@login_required
@require_POST
def logout_view(request):

    logout(request)

    messages.success(
        request,
        "Vous avez été déconnecté avec succès."
    )

    return redirect("accounts:login")


# ==========================================
# VERIFICATION DU ROLE TG
# ==========================================

def is_tg(user):

    if not user.is_authenticated:
        return False

    if user.is_superuser:
        return True

    try:
        profile = user.profile
    except UserProfile.DoesNotExist:
        return False

    return profile.role == "TRESORIER"


tg_required = user_passes_test(
    is_tg,
    login_url="accounts:login"
)


# ==========================================
# LISTE DES UTILISATEURS
# ==========================================

@login_required
@tg_required
def users_list(request):

    users = User.objects.select_related(
        "profile"
    ).order_by(
        "last_name",
        "first_name",
        "username"
    )

    return render(
        request,
        "accounts/users_list.html",
        {
            "users": users,
        }
    )


# ==========================================
# CREATION D'UN UTILISATEUR
# ==========================================

@login_required
@tg_required
def user_create(request):

    if request.method == "POST":

        form = UserCreateForm(request.POST)

        if form.is_valid():

            user = form.save()

            messages.success(
                request,
                f"Le compte {user.username} a été créé avec succès."
            )

            return redirect("accounts:users_list")

    else:
        form = UserCreateForm()

    return render(
        request,
        "accounts/user_create.html",
        {
            "form": form,
        }
    )


# ==========================================
# MODIFICATION D'UN UTILISATEUR
# ==========================================

@login_required
@tg_required
def user_update(request, user_id):

    target_user = User.objects.filter(
        pk=user_id
    ).first()

    if target_user is None:

        messages.error(
            request,
            "Utilisateur introuvable."
        )

        return redirect("accounts:users_list")

    if target_user.is_superuser:

        messages.error(
            request,
            "Le compte superadministrateur ne peut pas être modifié ici."
        )

        return redirect("accounts:users_list")

    if target_user == request.user:

        messages.warning(
            request,
            "Vous ne pouvez pas modifier votre propre compte depuis cette page."
        )

        return redirect("accounts:users_list")

    if request.method == "POST":

        form = UserUpdateForm(
            request.POST,
            instance=target_user
        )

        if form.is_valid():

            form.save()

            messages.success(
                request,
                f"Le compte {target_user.username} a été modifié avec succès."
            )

            return redirect("accounts:users_list")

    else:

        form = UserUpdateForm(
            instance=target_user
        )

    return render(
        request,
        "accounts/user_update.html",
        {
            "form": form,
            "target_user": target_user,
        }
    )


# ==========================================
# ACTIVATION / DESACTIVATION D'UN UTILISATEUR
# ==========================================

@login_required
@tg_required
@require_POST
def user_toggle_active(request, user_id):

    target_user = User.objects.filter(
        pk=user_id
    ).first()

    if target_user is None:

        messages.error(
            request,
            "Utilisateur introuvable."
        )

        return redirect("accounts:users_list")

    if target_user.is_superuser:

        messages.error(
            request,
            "Le compte superadministrateur ne peut pas être désactivé."
        )

        return redirect("accounts:users_list")

    if target_user == request.user:

        messages.error(
            request,
            "Vous ne pouvez pas désactiver votre propre compte."
        )

        return redirect("accounts:users_list")

    target_user.is_active = not target_user.is_active

    target_user.save(
        update_fields=["is_active"]
    )

    if target_user.is_active:

        messages.success(
            request,
            f"Le compte {target_user.username} a été activé."
        )

    else:

        messages.warning(
            request,
            f"Le compte {target_user.username} a été désactivé."
        )

    return redirect("accounts:users_list")
