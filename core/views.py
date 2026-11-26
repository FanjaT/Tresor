
from django.shortcuts import (
    render,
    redirect,
    get_object_or_404,
)
from django.http import Http404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.http import JsonResponse

from core.models import (
    Affectation,
    Courrier,
    Utilisateur,
    Transmission,
    Service,
    Notification,
)


# ============================================================
# CONFIGURATION DES MODULES
# ============================================================

MODULES = {
    "affectations": {
        "titre": "Gestion des affectations",
        "description": "Gestion et suivi de l'affectation des courriers aux services.",
        "template": "core/modules/affectations.html",
    },

    "transmissions": {
        "titre": "Gestion des transmissions",
        "description": "Suivi des transmissions et circulation des courriers.",
        "template": "core/modules/transmissions.html",
    },

    "archivages": {
        "titre": "Gestion des archives",
        "description": "Classement et consultation des courriers archivés.",
        "template": "core/modules/archivages.html",
    },

    "notifications": {
        "titre": "Notifications",
        "description": "Suivi des notifications de l'application.",
        "template": "core/modules/notifications.html",
    },

    "historique": {
        "titre": "Historique",
        "description": "Consultation de l'historique des actions.",
        "template": "core/modules/historique.html",
    },

    "administration": {
        "titre": "Administration",
        "description": "Gestion des paramètres et des éléments de configuration.",
        "template": "core/modules/administration.html",
    },

    "parametres": {
        "titre": "Paramètres",
        "description": "Configuration générale et préférences de l'application OPTresor.",
        "template": "core/modules/parametres.html",
    },
}


# ============================================================
# CORRESPONDANCE DES ROLES
# ============================================================

CORRESPONDANCE_ROLES = {
    "TG": "TRESORIER",
    "TRESORIER": "TRESORIER",
    "ACCUEIL": "ACCUEIL",
    "AGENT": "AGENT",
}


# ============================================================
# IDENTIFICATION DE L'UTILISATEUR METIER
# ============================================================

def obtenir_utilisateur_metier(request):

    try:
        profil = request.user.profile
    except Exception:
        return None, None

    role = CORRESPONDANCE_ROLES.get(profil.role)

    if not role:
        return None, None

    utilisateur = Utilisateur.objects.filter(
        username=request.user.username,
        role=role,
        actif=True
    ).first()

    return utilisateur, role


# ============================================================
# VUE PRINCIPALE DES MODULES
# ============================================================

@login_required
def module_view(request, module):

    # ========================================================
    # 1. VERIFICATION DU MODULE
    # ========================================================

    information = MODULES.get(module)

    if information is None:
        raise Http404("Module introuvable.")

    template = information["template"]

    context = {
        "module": module,
        "information": information,
    }

    # ========================================================
    # 2. IDENTIFICATION DE L'UTILISATEUR
    # ========================================================

    utilisateur_metier, role_utilisateur = (
        obtenir_utilisateur_metier(request)
    )

    if not utilisateur_metier:

        messages.error(
            request,
            "Votre compte ne possède pas de profil métier actif "
            "ou votre rôle n'est pas reconnu."
        )

        return redirect("login")

    context["role_utilisateur"] = role_utilisateur
    context["utilisateur_metier"] = utilisateur_metier

    # ========================================================
    # MODULE : GESTION DES AFFECTATIONS
    # ========================================================

    if module == "affectations":

        # ====================================================
        # 3. AUTORISATIONS
        # ====================================================

        peut_affecter = role_utilisateur == "TRESORIER"

        context["peut_affecter"] = peut_affecter

        # ====================================================
        # 4. TRAITEMENT DU FORMULAIRE
        # ====================================================

        if request.method == "POST":

            if not peut_affecter:

                messages.error(
                    request,
                    "Accès refusé : seul le Trésorier Général "
                    "peut effectuer une affectation."
                )

                return redirect(
                    "core:module",
                    module="affectations"
                )

            action = request.POST.get("action", "affecter")

            if action != "affecter":

                messages.error(
                    request,
                    "Action non reconnue."
                )

                return redirect(
                    "core:module",
                    module="affectations"
                )

            courrier_id = (
                request.POST.get("courrier")
                or request.POST.get("courrier_id")
            )

            agent_id = (
                request.POST.get("agent")
                or request.POST.get("agent_id")
            )

            observation = request.POST.get(
                "observation", ""
            ).strip()

            if not courrier_id or not agent_id:

                messages.error(
                    request,
                    "Veuillez sélectionner un courrier et un agent."
                )

                return redirect(
                    "core:module",
                    module="affectations"
                )

            try:

                with transaction.atomic():

                    # ----------------------------------------
                    # 5. VERIFICATION DU COURRIER
                    # ----------------------------------------

                    courrier = Courrier.objects.select_for_update().filter(
                        id=courrier_id
                    ).first()

                    if not courrier:

                        messages.error(
                            request,
                            "Le courrier sélectionné n'existe pas."
                        )

                        return redirect(
                            "core:module",
                            module="affectations"
                        )

                    # ----------------------------------------
                    # 6. VERIFICATION DE LA RECEPTION
                    # ----------------------------------------

                    reception_autorisee = Transmission.objects.filter(
                        courrier=courrier,
                        destinataire=utilisateur_metier,
                        statut="RECU"
                    ).exists()

                    if not reception_autorisee:

                        messages.error(
                            request,
                            "Ce courrier n'a pas encore été "
                            "réceptionné par ce Trésorier."
                        )

                        return redirect(
                            "core:module",
                            module="affectations"
                        )

                    # ----------------------------------------
                    # 7. VERIFICATION DE L'AGENT
                    # ----------------------------------------

                    agent = Utilisateur.objects.filter(
                        id=agent_id,
                        role="AGENT",
                        actif=True
                    ).first()

                    if not agent:

                        messages.error(
                            request,
                            "L'agent sélectionné est invalide ou inactif."
                        )

                        return redirect(
                            "core:module",
                            module="affectations"
                        )

                    # ----------------------------------------
                    # 8. VERIFICATION DES DOUBLONS
                    # ----------------------------------------

                    affectation_existante = Affectation.objects.filter(
                        courrier=courrier
                    ).exists()

                    if affectation_existante:

                        messages.error(
                            request,
                            "Ce courrier possède déjà une affectation."
                        )

                        return redirect(
                            "core:module",
                            module="affectations"
                        )

                    # ----------------------------------------
                    # 9. CREATION DE L'AFFECTATION
                    # ----------------------------------------

                    maintenant = timezone.now()

                    affectation = Affectation.objects.create(
                        courrier=courrier,
                        agent=agent,
                        affecte_par=utilisateur_metier,
                        date_affectation=maintenant,
                        observation=observation
                    )

                    # ----------------------------------------
                    # 10. NOTIFICATION AUTOMATIQUE DE L'AGENT
                    # ----------------------------------------

                    Notification.objects.create(
                        utilisateur=agent,
                        courrier=courrier,
                        message=(
                            f"Un nouveau courrier "
                            f"({courrier.reference}) "
                            "vous a été affecté par le "
                            "Trésorier Général."
                        ),
                        type="AFFECTATION",
                        lue=False,
                        date_creation=maintenant
                    )

                    # ----------------------------------------
                    # 11. MISE A JOUR DU COURRIER
                    # ----------------------------------------

                    courrier.statut = "AFFECTE"
                    courrier.date_modification = maintenant

                    courrier.save(
                        update_fields=[
                            "statut",
                            "date_modification"
                        ]
                    )

                # --------------------------------------------
                # 12. MESSAGE DE SUCCES
                # --------------------------------------------

                messages.success(
                    request,
                    f"Le courrier {courrier.reference} a été affecté "
                    f"à {agent.prenom or ''} {agent.nom} avec succès."
                )

            except Exception as erreur:

                print(
                    "ERREUR AFFECTATION MODULE :",
                    str(erreur),
                    flush=True
                )

                messages.error(
                    request,
                    "Une erreur est survenue pendant l'affectation. "
                    "Vérifiez les informations et réessayez."
                )

            return redirect(
                "core:module",
                module="affectations"
            )

        # ====================================================
        # 13. RECUPERATION DES AFFECTATIONS
        # ====================================================

        affectations = Affectation.objects.select_related(
            "courrier",
            "agent",
            "agent__service",
            "affecte_par"
        )

        # AGENT : UNIQUEMENT SES PROPRES DOSSIERS

        if role_utilisateur == "AGENT":

            affectations = affectations.filter(
                agent=utilisateur_metier
            )

        # ====================================================
        # 14. RECHERCHE
        # ====================================================

        recherche = request.GET.get("q", "").strip()

        if recherche:

            affectations = affectations.filter(
                Q(courrier__reference__icontains=recherche)
                | Q(courrier__objet__icontains=recherche)
                | Q(agent__nom__icontains=recherche)
                | Q(agent__prenom__icontains=recherche)
                | Q(agent__service__nom__icontains=recherche)
            )

        # ====================================================
        # 15. FILTRE PAR SERVICE
        # RESERVE AU TRESORIER
        # ====================================================

        service_id = request.GET.get("service", "").strip()

        if role_utilisateur == "TRESORIER" and service_id:

            affectations = affectations.filter(
                agent__service_id=service_id
            )

        affectations = list(
            affectations.order_by("-date_affectation")
        )

        # ====================================================
        # 16. COURRIERS DISPONIBLES
        # ====================================================

        courriers_disponibles = []

        if peut_affecter:

            ids_courriers_recus = Transmission.objects.filter(
                destinataire=utilisateur_metier,
                statut="RECU"
            ).values_list(
                "courrier_id",
                flat=True
            )

            ids_courriers_deja_affectes = Affectation.objects.values_list(
                "courrier_id",
                flat=True
            )

            courriers_disponibles = Courrier.objects.filter(
                id__in=ids_courriers_recus
            ).exclude(
                id__in=ids_courriers_deja_affectes
            ).order_by(
                "-date_enregistrement"
            ).distinct()

        # ====================================================
        # 17. AGENTS ET SERVICES
        # ====================================================

        if peut_affecter:

            agents = Utilisateur.objects.filter(
                role="AGENT",
                actif=True
            ).select_related(
                "service"
            ).order_by(
                "nom",
                "prenom"
            )

            services = Service.objects.filter(
                actif=True
            ).order_by("nom")

        else:

            agents = []
            services = []

        # ====================================================
        # 18. STATISTIQUES
        # ====================================================

        total_affectations = len(affectations)

        aujourd_hui = timezone.localdate()

        affectations_jour = sum(
            1
            for a in affectations
            if a.date_affectation
            and (
                timezone.localtime(a.date_affectation).date()
                if timezone.is_aware(a.date_affectation)
                else a.date_affectation.date()
            ) == aujourd_hui
        )

        affectations_en_attente = sum(
            1
            for a in affectations
            if a.date_fin is None
        )

        # ====================================================
        # 19. CONTEXTE DU TEMPLATE
        # ====================================================

        context.update({

            "affectations": affectations,

            "agents": agents,

            "services": services,

            "courriers_disponibles": courriers_disponibles,

            "peut_affecter": peut_affecter,

            "total_affectations": total_affectations,

            "affectations_jour": affectations_jour,

            "affectations_en_attente": affectations_en_attente,

        })

    # ========================================================
    # MODULE : NOTIFICATIONS
    # ========================================================

    elif module == "notifications":

        notifications = Notification.objects.filter(
            utilisateur=utilisateur_metier
        ).select_related(
            "courrier"
        ).order_by("-date_creation")

        context.update({
            "notifications": notifications,
            "nombre_non_lues": notifications.filter(
                lue=False
            ).count(),
        })

    # ========================================================
    # 20. AFFICHAGE DU MODULE
    # ========================================================

    return render(
        request,
        template,
        context
    )


# ============================================================
# MARQUER UNE NOTIFICATION COMME LUE
# ============================================================

@login_required
def marquer_notification_lue(request, notification_id):

    utilisateur_metier, role_utilisateur = (
        obtenir_utilisateur_metier(request)
    )

    if not utilisateur_metier:

        messages.error(
            request,
            "Utilisateur métier introuvable."
        )

        return redirect("login")

    notification = get_object_or_404(
        Notification,
        pk=notification_id,
        utilisateur=utilisateur_metier
    )

    if request.method == "POST":

        notification.lue = True

        notification.save(
            update_fields=["lue"]
        )

    return redirect(
        "core:module",
        module="notifications"
    )


# ============================================================
# ANCIENNE ROUTE DES NOTIFICATIONS
# CONSERVEE POUR COMPATIBILITE
# ============================================================

@login_required
def liste_notifications(request):

    return redirect(
        "core:module",
        module="notifications"
    )

@login_required
def compteur_notifications(request):

    utilisateur_metier, role_utilisateur = (
        obtenir_utilisateur_metier(request)
    )

    if not utilisateur_metier:
        return JsonResponse({
            "nombre": 0
        })

    nombre = Notification.objects.filter(
        utilisateur=utilisateur_metier,
        lue=False
    ).count()

    return JsonResponse({
        "nombre": nombre
    })

