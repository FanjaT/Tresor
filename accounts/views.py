
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User
from django.contrib.auth import logout
from django.contrib.auth.views import LoginView
from django.contrib import messages

from django.shortcuts import render, redirect
from django.views.decorators.http import require_POST
from django.urls import reverse

from django.db import transaction, IntegrityError
from django.utils import timezone

from .forms import UserCreateForm, UserUpdateForm
from .models import UserProfile

from core.models import Utilisateur as UtilisateurMetier


# ==========================================
# CORRESPONDANCE DES ROLES
# ==========================================

CORRESPONDANCE_ROLES = {
    "TG": "TRESORIER",
    "TRESORIER": "TRESORIER",
    "ACCUEIL": "ACCUEIL",
    "AGENT": "AGENT",
}


def obtenir_role_metier(role):

    return CORRESPONDANCE_ROLES.get(role)


# ==========================================
# CONNEXION
# ==========================================

class OPTresorLoginView(LoginView):

    template_name = "accounts/login.html"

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
# VERIFICATION ROLE TRESORIER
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

    return profile.role in ["TG", "TRESORIER"]


tg_required = user_passes_test(
    is_tg,
    login_url="accounts:login"
)



# ==========================================
# SYNCHRONISATION UTILISATEUR METIER
# ==========================================

SERVICE_NON_FOURNI = object()


def synchroniser_utilisateur_metier(
    user,
    ancien_username=None,
    service=SERVICE_NON_FOURNI,
    creer=True
):
    """
    Synchronise le compte Django avec la table
    core.Utilisateur.

    La fonction doit être appelée dans une transaction.
    """

    # 1. Récupération du profil
    try:
        profile = user.profile

    except UserProfile.DoesNotExist:
        raise ValueError(
            "Le profil de cet utilisateur n'existe pas."
        )

    # 2. Conversion du rôle
    role_metier = obtenir_role_metier(profile.role)

    if not role_metier:
        raise ValueError(
            f"Le rôle {profile.role} est invalide."
        )

    # 3. Recherche de l'utilisateur métier
    utilisateur_metier = None

    # Recherche avec l'ancien identifiant
    if ancien_username:
        utilisateur_metier = UtilisateurMetier.objects.filter(
            username=ancien_username
        ).first()

    # Recherche avec le nouvel identifiant
    if utilisateur_metier is None:
        utilisateur_metier = UtilisateurMetier.objects.filter(
            username=user.username
        ).first()

    # 4. Données à synchroniser
    donnees = {
        "username": user.username,
        "nom": user.last_name,
        "prenom": user.first_name,
        "email": user.email.strip() or None,
        "password": user.password,
        "role": role_metier,
        "actif": user.is_active,
    }

    # 5. Mise à jour de l'utilisateur métier
    if utilisateur_metier:

        for champ, valeur in donnees.items():
            setattr(
                utilisateur_metier,
                champ,
                valeur
            )

        # Modifier le service uniquement
        # lorsqu'un nouveau service est fourni.
        if service is not SERVICE_NON_FOURNI:
            utilisateur_metier.service = service

        utilisateur_metier.save()

        return utilisateur_metier

    # 6. Vérification avant création
    if not creer:
        raise ValueError(
            "Utilisateur métier introuvable."
        )

    # 7. Création d'un nouvel utilisateur métier
    donnees["service"] = (
        None if service is SERVICE_NON_FOURNI else service
    )

    donnees["date_creation"] = timezone.now()

    utilisateur_metier = UtilisateurMetier.objects.create(
        **donnees
    )

    return utilisateur_metier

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

            try:

                with transaction.atomic():

                    # 1. Création compte Django
                    user = form.save()

                    # 2. Création utilisateur métier
                    synchroniser_utilisateur_metier(
                        user=user,
                        service=form.cleaned_data.get("service"),
                        creer=True
                    )

                messages.success(
                    request,
                    (
                        f"Le compte {user.username} a été créé "
                        "avec succès et enregistré dans les utilisateurs métier."
                    )
                )

                return redirect("accounts:users_list")

            except IntegrityError:

                messages.error(
                    request,
                    (
                        "Erreur : un identifiant ou une adresse email "
                        "existe déjà dans la base métier."
                    )
                )

            except Exception as e:

                messages.error(
                    request,
                    f"Erreur lors de la création : {str(e)}"
                )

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

        ancien_username = target_user.username

        form = UserUpdateForm(
            request.POST,
            instance=target_user
        )

        if form.is_valid():

            try:

                with transaction.atomic():

                    # 1. Modification compte Django et profil
                    user = form.save()

                    # 2. Synchronisation métier
                    synchroniser_utilisateur_metier(
                        user=user,
                        ancien_username=ancien_username,
                        service=form.cleaned_data.get("service"),
                        creer=True
                    )

                messages.success(
                    request,
                    (
                        f"Le compte {user.username} a été modifié "
                        "et synchronisé avec l'application métier."
                    )
                )

                return redirect("accounts:users_list")

            except IntegrityError:

                messages.error(
                    request,
                    "Erreur : identifiant ou email déjà utilisé dans la base métier."
                )

            except Exception as e:

                messages.error(
                    request,
                    f"Erreur lors de la modification : {str(e)}"
                )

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
# ACTIVATION / DESACTIVATION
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

    try:

        with transaction.atomic():

            # Modification du compte Django
            target_user.is_active = not target_user.is_active

            target_user.save(
                update_fields=["is_active"]
            )

            # Synchronisation métier
            synchroniser_utilisateur_metier(
                user=target_user,
                creer=True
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

    except IntegrityError:

        messages.error(
            request,
            "Erreur lors de la synchronisation avec la base métier."
        )

    except Exception as e:

        messages.error(
            request,
            f"Erreur : {str(e)}"
        )

    return redirect("accounts:users_list")
