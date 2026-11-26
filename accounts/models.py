
from django.conf import settings
from django.db import models


class UserProfile(models.Model):

    # ======================================
    # ROLES DISPONIBLES
    # ======================================

    ROLE_CHOICES = [
        ("TRESORIER", "Trésorier Général"),
        ("ACCUEIL", "Accueil"),
        ("AGENT", "Agent"),
    ]

    # ======================================
    # RELATION AVEC L'UTILISATEUR DJANGO
    # ======================================

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
        verbose_name="Utilisateur"
    )

    # ======================================
    # ROLE DE L'UTILISATEUR
    # ======================================

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default="AGENT",
        verbose_name="Rôle"
    )

    # ======================================
    # DATE DE CREATION
    # ======================================

    date_creation = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Date de création"
    )

    # ======================================
    # AFFICHAGE
    # ======================================

    def __str__(self):
        return (
            f"{self.user.username} - "
            f"{self.get_role_display()}"
        )

    # ======================================
    # META
    # ======================================

    class Meta:
        verbose_name = "Profil utilisateur"
        verbose_name_plural = "Profils utilisateurs"
        ordering = ["user__last_name", "user__first_name"]
