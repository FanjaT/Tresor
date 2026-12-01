
from django import forms
from django.contrib.auth.models import User, Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import UserProfile
from core.models import Service, Utilisateur as UtilisateurMetier


ROLES = [
    ("TG", "Trésorier Général"),
    ("ACCUEIL", "Accueil"),
    ("AGENT", "Agent"),
]


def obtenir_role_metier(role):
    correspondance = {
        "TG": "TRESORIER",
        "TRESORIER": "TRESORIER",
        "ACCUEIL": "ACCUEIL",
        "AGENT": "AGENT",
    }
    return correspondance.get(role)


def synchroniser_utilisateur_metier(user, service=None):
    """
    Synchronise le compte Django avec la table métier utilisateur.
    Le mot de passe reste sous forme de hash Django.
    """
    try:
        profile = user.profile
    except UserProfile.DoesNotExist:
        raise ValueError("Le profil de cet utilisateur n'existe pas.")

    role_metier = obtenir_role_metier(profile.role)

    if not role_metier:
        raise ValueError("Le rôle de cet utilisateur est invalide.")

    utilisateur_metier = UtilisateurMetier.objects.filter(
        username=user.username
    ).first()

    donnees = {
        "username": user.username,
        "nom": user.last_name or "",
        "prenom": user.first_name or "",
        "email": (user.email or "").strip() or None,
        "password": user.password,
        "role": role_metier,
        "actif": user.is_active,
        "service": service,
    }

    if utilisateur_metier:
        for champ, valeur in donnees.items():
            setattr(utilisateur_metier, champ, valeur)

        utilisateur_metier.save()
        return utilisateur_metier

    donnees["date_creation"] = timezone.now()

    return UtilisateurMetier.objects.create(**donnees)


class UserCreateForm(forms.ModelForm):

    role = forms.ChoiceField(
        choices=ROLES,
        label="Rôle",
        widget=forms.Select(attrs={"class": "form-select"})
    )

    service = forms.ModelChoiceField(
        queryset=Service.objects.filter(actif=True).order_by("nom"),
        label="Service",
        required=False,
        empty_label="Sélectionner un service",
        widget=forms.Select(attrs={"class": "form-select"})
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
        fields = [
            "last_name",
            "first_name",
            "username",
            "email",
        ]

        labels = {
            "last_name": "Nom",
            "first_name": "Prénom",
            "username": "Nom d'utilisateur",
            "email": "Adresse e-mail",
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
                "placeholder": "Identifiant"
            }),
            "email": forms.EmailInput(attrs={
                "class": "form-control",
                "placeholder": "Adresse e-mail"
            }),
        }

    def clean(self):
        cleaned_data = super().clean()

        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")
        role = cleaned_data.get("role")

        if password and confirm_password and password != confirm_password:
            self.add_error(
                "confirm_password",
                "Les deux mots de passe ne correspondent pas."
            )

        if password:
            try:
                validate_password(password)
            except ValidationError as errors:
                self.add_error("password", errors)

        if role in ["TG", "ACCUEIL"]:
            existe = UserProfile.objects.filter(role=role).exists()

            if existe:
                self.add_error(
                    "role",
                    "Un compte avec ce rôle existe déjà."
                )

        return cleaned_data

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)

        user.set_password(self.cleaned_data["password"])

        if not commit:
            return user

        user.save()

        role_name = self.cleaned_data["role"]
        service = self.cleaned_data.get("service")

        UserProfile.objects.create(
            user=user,
            role=role_name
        )

        group, _ = Group.objects.get_or_create(name=role_name)
        user.groups.add(group)

        synchroniser_utilisateur_metier(
            user=user,
            service=service
        )

        return user


class UserUpdateForm(forms.ModelForm):

    role = forms.ChoiceField(
        choices=ROLES,
        label="Rôle",
        widget=forms.Select(attrs={"class": "form-select"})
    )

    service = forms.ModelChoiceField(
        queryset=Service.objects.filter(actif=True).order_by("nom"),
        label="Service",
        required=False,
        empty_label="Aucun service sélectionné",
        widget=forms.Select(attrs={"class": "form-select"})
    )

    class Meta:
        model = User
        fields = [
            "last_name",
            "first_name",
            "username",
            "email",
        ]

        labels = {
            "last_name": "Nom",
            "first_name": "Prénom",
            "username": "Nom d'utilisateur",
            "email": "Adresse e-mail",
        }

        widgets = {
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk:
            try:
                profile = self.instance.profile
                self.fields["role"].initial = profile.role
            except UserProfile.DoesNotExist:
                self.fields["role"].initial = "AGENT"

            utilisateur_metier = UtilisateurMetier.objects.filter(
                username=self.instance.username
            ).first()

            if utilisateur_metier:
                self.fields["service"].initial = utilisateur_metier.service_id

    def clean_role(self):
        role = self.cleaned_data["role"]

        if role in ["TG", "ACCUEIL"]:
            existe = UserProfile.objects.filter(
                role=role
            ).exclude(
                user=self.instance
            ).exists()

            if existe:
                raise forms.ValidationError(
                    "Un compte avec ce rôle existe déjà."
                )

        return role

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)

        if not commit:
            return user

        user.save()

        role_name = self.cleaned_data["role"]
        service = self.cleaned_data.get("service")

        profile, _ = UserProfile.objects.get_or_create(
            user=user,
            defaults={"role": role_name}
        )

        profile.role = role_name
        profile.save()

        role_groups = Group.objects.filter(
            name__in=[role[0] for role in ROLES]
        )

        user.groups.remove(*role_groups)

        group, _ = Group.objects.get_or_create(name=role_name)
        user.groups.add(group)

        synchroniser_utilisateur_metier(
            user=user,
            service=service
        )

        return user
