
import unicodedata

from core.models import Notification, Utilisateur


ROLE_TRESORIER = "TRESORIER"
ROLE_ACCUEIL = "ACCUEIL"
ROLE_AGENT = "AGENT"


def normaliser_role(role):
    """
    Normalise un rôle pour éviter les problèmes d'espaces,
    d'accents et de différences entre majuscules/minuscules.
    """
    if not role:
        return ""

    role = str(role).strip().upper()
    role = unicodedata.normalize("NFKD", role)

    role = "".join(
        caractere
        for caractere in role
        if not unicodedata.combining(caractere)
    )

    return "".join(
        caractere
        for caractere in role
        if caractere.isalnum()
    )


def role_metier_canonique(role):
    """
    Retourne le rôle métier standardisé.
    """
    valeur = normaliser_role(role)

    if valeur in ("TG", "TRESORIER", "TRESORIERGENERAL"):
        return ROLE_TRESORIER

    if valeur == "ACCUEIL":
        return ROLE_ACCUEIL

    if valeur == "AGENT":
        return ROLE_AGENT

    return None


def obtenir_utilisateurs_actifs():
    """
    Retourne uniquement les utilisateurs métier actifs.
    """
    return Utilisateur.objects.filter(actif=True).order_by("id")


def obtenir_utilisateurs_par_role(role):
    """
    Recherche les utilisateurs métier actifs selon leur rôle canonique.
    Reconnaît notamment TG, TRESORIER et TRESORIER GENERAL.
    """
    role_recherche = role_metier_canonique(role)

    if not role_recherche:
        return []

    return [
        utilisateur
        for utilisateur in obtenir_utilisateurs_actifs()
        if role_metier_canonique(utilisateur.role) == role_recherche
    ]


def creer_notification(
    utilisateur,
    message,
    type_notification,
    courrier=None
):
    """
    Crée une notification pour un utilisateur métier.
    Notification.utilisateur référence core.Utilisateur.
    """

    if utilisateur is None:
        return None

    # Vérifier que l'utilisateur appartient bien à la table métier.
    if not isinstance(utilisateur, Utilisateur):
        raise TypeError(
            "La notification doit être destinée à un utilisateur métier "
            "core.Utilisateur et non à un utilisateur Django."
        )

    if not utilisateur.actif:
        return None

    return Notification.objects.create(
        utilisateur=utilisateur,
        courrier=courrier,
        message=message,
        type=type_notification,
        lue=False
    )


def notifier_role(
    role,
    message,
    type_notification,
    courrier=None,
    utilisateur_exclu=None
):
    """
    Notifie tous les utilisateurs métier actifs ayant le rôle demandé.

    Exemple :
        notifier_role(
            role="TRESORIER",
            message="Un nouveau courrier est disponible.",
            type_notification="TRANSMISSION",
            courrier=courrier
        )

    Les rôles TG, TRESORIER et TRESORIER GENERAL
    sont considérés comme équivalents.
    """

    utilisateurs = obtenir_utilisateurs_par_role(role)

    notifications = []

    for utilisateur in utilisateurs:

        if (
            utilisateur_exclu
            and utilisateur.pk == utilisateur_exclu.pk
        ):
            continue

        notification = creer_notification(
            utilisateur=utilisateur,
            message=message,
            type_notification=type_notification,
            courrier=courrier
        )

        if notification:
            notifications.append(notification)

    return notifications


def notifier_tresoriers(
    message,
    type_notification,
    courrier=None,
    utilisateur_exclu=None
):
    """
    Raccourci pour notifier tous les Trésoriers métier actifs.
    """

    return notifier_role(
        role=ROLE_TRESORIER,
        message=message,
        type_notification=type_notification,
        courrier=courrier,
        utilisateur_exclu=utilisateur_exclu
    )


def notifier_agents(
    message,
    type_notification,
    courrier=None,
    utilisateur_exclu=None
):
    """
    Raccourci pour notifier tous les agents métier actifs.
    """

    return notifier_role(
        role=ROLE_AGENT,
        message=message,
        type_notification=type_notification,
        courrier=courrier,
        utilisateur_exclu=utilisateur_exclu
    )


def notifier_accueil(
    message,
    type_notification,
    courrier=None,
    utilisateur_exclu=None
):
    """
    Raccourci pour notifier tous les utilisateurs Accueil actifs.
    """

    return notifier_role(
        role=ROLE_ACCUEIL,
        message=message,
        type_notification=type_notification,
        courrier=courrier,
        utilisateur_exclu=utilisateur_exclu
    )
