
from core.models import Notification, Utilisateur


def creer_notification(utilisateur, message, type_notification, courrier=None):
    """
    Crée une notification pour un utilisateur.
    """

    if utilisateur is None:
        return None

    return Notification.objects.create(
        utilisateur=utilisateur,
        courrier=courrier,
        message=message,
        type=type_notification,
        lue=False
    )


def notifier_role(role, message, type_notification, courrier=None,
                  utilisateur_exclu=None):

    utilisateurs = Utilisateur.objects.filter(role=role)

    if utilisateur_exclu:
        utilisateurs = utilisateurs.exclude(pk=utilisateur_exclu.pk)

    notifications = []

    for utilisateur in utilisateurs:
        notifications.append(
            creer_notification(
                utilisateur=utilisateur,
                message=message,
                type_notification=type_notification,
                courrier=courrier
            )
        )

    return notifications
