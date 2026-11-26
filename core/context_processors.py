
from core.models import Notification, Utilisateur


def obtenir_nombre_notifications(request):

    nombre = 0

    if not request.user.is_authenticated:
        return {"nombre_notifications_non_lues": 0}

    correspondance_roles = {
        "TG": "TRESORIER",
        "TRESORIER": "TRESORIER",
        "ACCUEIL": "ACCUEIL",
        "AGENT": "AGENT",
    }

    try:
        profil = request.user.profile

        role = correspondance_roles.get(profil.role)

        if not role:
            return {"nombre_notifications_non_lues": 0}

        utilisateur = Utilisateur.objects.filter(
            username=request.user.username,
            role=role,
            actif=True
        ).first()

        if utilisateur:
            nombre = Notification.objects.filter(
                utilisateur=utilisateur,
                lue=False
            ).count()

    except Exception:
        nombre = 0

    return {
        "nombre_notifications_non_lues": nombre
    }
