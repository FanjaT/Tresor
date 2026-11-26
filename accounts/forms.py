
from django import forms
from django.contrib.auth.models import User, Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import UserProfile


# ==========================================
# ROLES DISPONIBLES
# ==========================================

ROLES = [
    ("TG", "Trésorier Général"),
    ("ACCUEIL", "Accueil"),
    ("AGENT", "Agent"),
]


# ==========================================
# FORMULAIRE DE CREATION D'UTILISATEUR
# ==========================================

class UserCreateForm(forms.ModelForm):

    role = forms.ChoiceField(
        choices=ROLES,
        label="Rôle",
        widget=forms.Select(attrs={
            "class": "form-select"
        })
    )

    password = forms.CharField(
        label="Mot de passe",
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "placeholder": "Mot de passe"
        })
    )

    confirm_password = forms.CharField(
        label="Confirmer le mot de passe",
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "placeholder": "Confirmer le mot de passe"
        })
    )

    class Meta:
        model = User
        fields = ["last_name", "first_name", "username"]

        labels = {
            "last_name": "Nom",
            "first_name": "Prénom",
            "username": "Nom d'utilisateur",
        }

        widgets = {
            "last_name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Nom"
            }),
            "first_name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Prénom"
            }),
            "username": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Identifiant de connexion"
            }),
        }

    # ======================================
    # VALIDATION
    # ======================================

    def clean(self):
        cleaned_data = super().clean()

        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")
        role = cleaned_data.get("role")

        # Vérification de la confirmation
        if password and confirm_password and password != confirm_password:
            self.add_error(
                "confirm_password",
                "Les deux mots de passe ne correspondent pas."
            )

        # Validation des règles de sécurité Django
        if password:
            try:
                validate_password(password)
            except ValidationError as errors:
                self.add_error("password", errors)

        # Limitation des comptes TG et ACCUEIL
        if role in ["TG", "ACCUEIL"]:
            role_exists = UserProfile.objects.filter(
                role=role
            ).exists()

            if role_exists:
                role_label = dict(ROLES).get(role, role)

                self.add_error(
                    "role",
                    f"Un compte {role_label} existe déjà. "
                    "La création d'un autre compte est interdite."
                )

        return cleaned_data

    # ======================================
    # ENREGISTREMENT
    # ======================================

    @transaction.atomic
    def save(self, commit=True):

        user = super().save(commit=False)

        user.set_password(self.cleaned_data["password"])

        if not commit:
            return user

        user.save()

        role_name = self.cleaned_data["role"]

        # Création du profil
        UserProfile.objects.create(
            user=user,
            role=role_name
        )

        # Attribution du groupe correspondant au rôle
        group, _ = Group.objects.get_or_create(
            name=role_name
        )

        user.groups.add(group)

        return user


# ==========================================
# FORMULAIRE DE MODIFICATION D'UTILISATEUR
# ==========================================

class UserUpdateForm(forms.ModelForm):

    role = forms.ChoiceField(
        choices=ROLES,
        label="Rôle",
        widget=forms.Select(attrs={
            "class": "form-select"
        })
    )

    class Meta:
        model = User
        fields = ["last_name", "first_name", "username"]

        labels = {
            "last_name": "Nom",
            "first_name": "Prénom",
            "username": "Nom d'utilisateur",
        }

        widgets = {
            "last_name": forms.TextInput(attrs={
                "class": "form-control"
            }),
            "first_name": forms.TextInput(attrs={
                "class": "form-control"
            }),
            "username": forms.TextInput(attrs={
                "class": "form-control"
            }),
        }

    # ======================================
    # INITIALISATION DU FORMULAIRE
    # ======================================

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk:
            try:
                self.fields["role"].initial = (
                    self.instance.profile.role
                )
            except UserProfile.DoesNotExist:
                self.fields["role"].initial = "AGENT"

    # ======================================
    # VALIDATION DU ROLE
    # ======================================

    def clean_role(self):
        role = self.cleaned_data.get("role")

        if role in ["TG", "ACCUEIL"]:

            profiles = UserProfile.objects.filter(
                role=role
            )

            # Exclure le profil de l'utilisateur actuel
            if self.instance and self.instance.pk:
                profiles = profiles.exclude(
                    user=self.instance
                )

            if profiles.exists():
                role_label = dict(ROLES).get(role, role)

                raise ValidationError(
                    f"Un compte {role_label} existe déjà."
                )

        return role

    # ======================================
    # ENREGISTREMENT DES MODIFICATIONS
    # ======================================

    @transaction.atomic
    def save(self, commit=True):

        user = super().save(commit=commit)

        if not commit:
            return user

        role_name = self.cleaned_data["role"]

        # Récupération ou création du profil
        profile, created = UserProfile.objects.get_or_create(
            user=user,
            defaults={
                "role": role_name
            }
        )

        # Mise à jour du rôle
        if not created:
            profile.role = role_name
            profile.save(update_fields=["role"])

        # Synchronisation des groupes Django
        role_groups = Group.objects.filter(
            name__in=[role[0] for role in ROLES]
        )

        user.groups.remove(*role_groups)

        group, _ = Group.objects.get_or_create(
            name=role_name
        )

        user.groups.add(group)

        return user
