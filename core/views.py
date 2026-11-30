from django.views.decorators.http import require_http_methods
from django.shortcuts import (
    render,
    redirect,
    get_object_or_404,
)
from django.http import (
    Http404,
    HttpResponseForbidden,
    JsonResponse,
)
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.utils.dateparse import parse_date
from core.models import (
    Affectation,
    Courrier,
    Utilisateur,
    Transmission,
    Service,
    Notification,
    DemandeCloture,
    Historique,
    Archive,
)


# ============================================================
# CONFIGURATION DES MODULES
# ============================================================

MODULES = {
    "affectations": {
        "titre": "Gestion des affectations",
        "description": "Consultation et suivi des affectations des courriers.",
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

    "clotures": {
        "titre": "Gestion des clôtures",
        "description": "Suivi, validation et consultation des demandes de clôture.",
        "template": "core/modules/clotures.html",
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

    if not request.user.is_authenticated:
        return None, None

    try:
        profil = request.user.profile
        role_brut = (profil.role or "").strip().upper()

    except Exception:
        return None, None

    role = CORRESPONDANCE_ROLES.get(role_brut)

    if not role:
        return None, None

    roles_metier = {
        "TRESORIER": ["TG", "TRESORIER"],
        "ACCUEIL": ["ACCUEIL"],
        "AGENT": ["AGENT"],
    }

    utilisateur = Utilisateur.objects.filter(
        username=request.user.username,
        role__in=roles_metier[role],
        actif=True
    ).first()

    return utilisateur, role


# ============================================================
# VUE PRINCIPALE DES MODULES
# ============================================================

@login_required
def module_view(request, module):

    # --------------------------------------------------------
    # 1. VERIFICATION DU MODULE
    # --------------------------------------------------------

    information = MODULES.get(module)

    if information is None:
        raise Http404("Module introuvable.")

    template = information["template"]

    context = {
        "module": module,
        "information": information,
    }

    # --------------------------------------------------------
    # 2. IDENTIFICATION DE L'UTILISATEUR
    # --------------------------------------------------------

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

        if role_utilisateur == "ACCUEIL":
            return redirect("courriers:liste")

        if role_utilisateur not in ("TRESORIER", "AGENT"):
            return HttpResponseForbidden(
                "Vous n'avez pas accès à ce module."
            )

        affectations_base = Affectation.objects.select_related(
            "courrier",
            "agent",
            "agent__service",
            "affecte_par"
        )

        if role_utilisateur == "AGENT":
            affectations_base = affectations_base.filter(
                agent=utilisateur_metier
            )

        total_affectations = affectations_base.count()

        affectations_jour = affectations_base.filter(
            date_affectation__date=timezone.localdate()
        ).count()

        affectations_en_attente = affectations_base.filter(
            date_fin__isnull=True
        ).count()

        recherche = request.GET.get("q", "").strip()

        affectations = affectations_base

        if recherche:
            affectations = affectations.filter(
                Q(courrier__reference__icontains=recherche)
                | Q(courrier__objet__icontains=recherche)
                | Q(agent__nom__icontains=recherche)
                | Q(agent__prenom__icontains=recherche)
                | Q(agent__service__nom__icontains=recherche)
            )

        service_filtre = request.GET.get(
            "service", ""
        ).strip()

        if role_utilisateur == "TRESORIER" and service_filtre:

            if service_filtre.isdigit():
                affectations = affectations.filter(
                    agent__service_id=int(service_filtre)
                )
            else:
                service_filtre = ""

        affectations = affectations.order_by(
            "-date_affectation",
            "-id"
        )

        paginator = Paginator(affectations, 10)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

        if role_utilisateur == "TRESORIER":
            services = Service.objects.filter(
                actif=True
            ).order_by("nom")
        else:
            services = Service.objects.none()

        context.update({

            "affectations": page_obj,
            "page_obj": page_obj,
            "paginator": paginator,

            "total_affectations": total_affectations,
            "affectations_jour": affectations_jour,
            "affectations_en_attente": affectations_en_attente,

            "recherche": recherche,
            "service_filtre": service_filtre,

            "services": services,

            "peut_affecter": False,

            "agents": Utilisateur.objects.none(),
            "courriers_disponibles": Courrier.objects.none(),

            "statuts_transmission": (
                Transmission._meta.get_field("statut").choices
            ),
        })

    # ========================================================
    # MODULE : GESTION DES TRANSMISSIONS
    # ========================================================

    elif module == "transmissions":

        if role_utilisateur not in (
            "TRESORIER",
            "ACCUEIL",
            "AGENT"
        ):
            return HttpResponseForbidden(
                "Vous n'avez pas accès à ce module."
            )

        transmissions_base = Transmission.objects.select_related(
            "courrier",
            "expediteur",
            "destinataire"
        )

        if role_utilisateur == "ACCUEIL":

            transmissions_base = transmissions_base.filter(
                courrier__enregistre_par=utilisateur_metier
            )

        elif role_utilisateur == "AGENT":

            courriers_affectes = Affectation.objects.filter(
                agent=utilisateur_metier,
                date_fin__isnull=True
            ).values_list(
                "courrier_id",
                flat=True
            )

            transmissions_base = transmissions_base.filter(
                courrier_id__in=courriers_affectes
            ).distinct()

        total_transmissions = transmissions_base.count()

        transmissions_jour = transmissions_base.filter(
            date_transmission__date=timezone.localdate()
        ).count()

        transmissions_en_attente = transmissions_base.filter(
            date_reception__isnull=True
        ).count()

        transmissions_en_cours = transmissions_base.filter(
            date_reception__isnull=False
        ).count()

        recherche = request.GET.get("q", "").strip()

        transmissions = transmissions_base

        if recherche:
            transmissions = transmissions.filter(
                Q(courrier__reference__icontains=recherche)
                | Q(courrier__objet__icontains=recherche)
            )

        statut_filtre = request.GET.get(
            "statut", ""
        ).strip()

        if statut_filtre:
            transmissions = transmissions.filter(
                statut=statut_filtre
            )

        transmissions = transmissions.order_by(
            "-date_transmission",
            "-id"
        )

        paginator = Paginator(transmissions, 10)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

        context.update({

            "transmissions": page_obj,
            "page_obj": page_obj,
            "paginator": paginator,

            "total_transmissions": total_transmissions,
            "transmissions_jour": transmissions_jour,
            "transmissions_en_attente": transmissions_en_attente,
            "transmissions_en_cours": transmissions_en_cours,

            "recherche": recherche,
            "statut_filtre": statut_filtre,

            "peut_affecter": role_utilisateur == "TRESORIER",
            "peut_confirmer_reception": role_utilisateur == "AGENT",
            "peut_traiter": role_utilisateur == "AGENT",
            "peut_demander_cloture": role_utilisateur == "AGENT",
            "peut_superviser": role_utilisateur == "TRESORIER",
            "peut_consulter_tous": role_utilisateur == "TRESORIER",
        })

    # ========================================================
    # MODULE : GESTION DES CLOTURES
    # ========================================================

    elif module == "clotures":

        # ----------------------------------------------------
        # 1. AUTORISATIONS
        # ----------------------------------------------------

        if role_utilisateur not in (
            "TRESORIER",
            "ACCUEIL",
            "AGENT"
        ):
            return HttpResponseForbidden(
                "Vous n'avez pas accès à ce module."
            )

        # ----------------------------------------------------
        # 2. RECUPERATION DES DEMANDES
        # ----------------------------------------------------

        demandes_base = DemandeCloture.objects.select_related(
            "courrier",
            "demandeur",
            "valideur"
        )

        # ----------------------------------------------------
        # 3. FILTRAGE SELON LE ROLE
        # ----------------------------------------------------

        if role_utilisateur == "TRESORIER":

            # Le trésorier consulte toutes les demandes.
            pass

        elif role_utilisateur == "ACCUEIL":

            demandes_base = demandes_base.filter(
                courrier__enregistre_par=utilisateur_metier
            )

        elif role_utilisateur == "AGENT":

            demandes_base = demandes_base.filter(
                courrier__affectation__agent=utilisateur_metier
            ).distinct()

        # ----------------------------------------------------
        # 4. STATISTIQUES
        # Calculées avant les filtres de recherche.
        # ----------------------------------------------------

        statistiques = {
            "total": demandes_base.count(),

            "attente": demandes_base.filter(
                decision="EN_ATTENTE"
            ).count(),

            "validees": demandes_base.filter(
                decision="VALIDEE"
            ).count(),

            "refusees": demandes_base.filter(
                decision="REFUSEE"
            ).count(),
        }

        # ----------------------------------------------------
        # 5. RECHERCHE
        # ----------------------------------------------------

        recherche = request.GET.get("q", "").strip()

        demandes = demandes_base

        if recherche:
            demandes = demandes.filter(
                Q(courrier__reference__icontains=recherche)
                | Q(courrier__objet__icontains=recherche)
                | Q(demandeur__nom__icontains=recherche)
                | Q(demandeur__prenom__icontains=recherche)
            )

        # ----------------------------------------------------
        # 6. FILTRE PAR DECISION
        # ----------------------------------------------------

        decision = request.GET.get(
            "decision", ""
        ).strip()

        decisions_valides = [
            "EN_ATTENTE",
            "VALIDEE",
            "REFUSEE"
        ]

        if decision in decisions_valides:
            demandes = demandes.filter(
                decision=decision
            )

        # ----------------------------------------------------
        # 7. TRI
        # ----------------------------------------------------

        demandes = demandes.order_by(
            "-date_demande",
            "-id"
        )

        # ----------------------------------------------------
        # 8. COURRIERS POUVANT ETRE CLOTURES
        # AGENT UNIQUEMENT
        # ----------------------------------------------------

        courriers_a_cloturer = Courrier.objects.none()

        if role_utilisateur == "AGENT":

            courriers_a_cloturer = Courrier.objects.filter(
                affectation__agent=utilisateur_metier,
                statut="TRAITE"
            ).exclude(
                demandecloture__isnull=False
            ).select_related(
                "service"
            ).order_by(
                "-date_modification"
            )

        # ----------------------------------------------------
        # 9. COURRIERS ENREGISTRES
        # ACCUEIL UNIQUEMENT
        # ----------------------------------------------------

        courriers_accueil = Courrier.objects.none()

        if role_utilisateur == "ACCUEIL":

            courriers_accueil = Courrier.objects.filter(
                enregistre_par=utilisateur_metier
            ).select_related(
                "service"
            ).order_by(
                "-date_enregistrement"
            )

        # ----------------------------------------------------
        # 10. PAGINATION
        # ----------------------------------------------------

        paginator = Paginator(demandes, 10)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

        # ----------------------------------------------------
        # 11. CONTEXTE
        # ----------------------------------------------------

        context.update({

            "demandes": page_obj,
            "page_obj": page_obj,
            "paginator": paginator,

            "statistiques": statistiques,

            "recherche": recherche,
            "decision_selectionnee": decision,

            "courriers_a_cloturer": courriers_a_cloturer,
            "courriers_accueil": courriers_accueil,

            "role": role_utilisateur,

            "peut_demander_cloture": (
                role_utilisateur == "AGENT"
            ),

            "peut_valider_cloture": (
                role_utilisateur == "TRESORIER"
            ),

            "peut_consulter_toutes_clotures": (
                role_utilisateur == "TRESORIER"
            ),
        })

    # ========================================================
    # MODULE : NOTIFICATIONS
    # ========================================================

    elif module == "notifications":

        notifications = Notification.objects.filter(
            utilisateur=utilisateur_metier
        ).select_related(
            "courrier"
        ).order_by(
            "-date_creation"
        )

        paginator = Paginator(notifications, 10)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

        context.update({

            "notifications": page_obj,
            "page_obj": page_obj,
            "paginator": paginator,

            "nombre_non_lues": notifications.filter(
                lue=False
            ).count(),
        })

    # ========================================================
    # AFFICHAGE DU MODULE
    # ========================================================

    return render(
        request,
        template,
        context
    )


# ============================================================
# DEMANDER UNE CLOTURE
# AGENT UNIQUEMENT
# ============================================================

@login_required
@require_POST
def demander_cloture(request):

    utilisateur_metier, role = obtenir_utilisateur_metier(request)

    if not utilisateur_metier:
        messages.error(
            request,
            "Utilisateur métier introuvable."
        )
        return redirect("login")

    if role != "AGENT":
        return HttpResponseForbidden(
            "Seuls les agents peuvent demander une clôture."
        )

    courrier_id = request.POST.get("courrier")
    motif = request.POST.get("motif", "").strip()

    if not courrier_id:
        messages.error(
            request,
            "Veuillez sélectionner un courrier."
        )
        return redirect(
            "core:module",
            module="clotures"
        )

    with transaction.atomic():

        courrier = get_object_or_404(
            Courrier.objects.select_for_update(),
            pk=courrier_id
        )

        # Vérification de l'affectation.
        affectation = Affectation.objects.filter(
            courrier=courrier,
            agent=utilisateur_metier
        ).first()

        if not affectation:
            return HttpResponseForbidden(
                "Ce courrier ne vous est pas affecté."
            )

        # Vérification du statut.
        if courrier.statut != "TRAITE":

            messages.error(
                request,
                "Le courrier doit être traité avant de demander sa clôture."
            )

            return redirect(
                "core:module",
                module="clotures"
            )

        # Vérification d'une demande existante.
        if DemandeCloture.objects.filter(
            courrier=courrier
        ).exists():

            messages.warning(
                request,
                "Une demande de clôture existe déjà pour ce courrier."
            )

            return redirect(
                "core:module",
                module="clotures"
            )

        maintenant = timezone.now()

        ancien_statut = courrier.statut

        # Création de la demande.
        DemandeCloture.objects.create(
            courrier=courrier,
            demandeur=utilisateur_metier,
            decision="EN_ATTENTE",
            date_demande=maintenant,
            motif=motif or None
        )

        # Changement du statut du courrier.
        courrier.statut = "EN_ATTENTE_CLOTURE"
        courrier.date_modification = maintenant

        courrier.save(
            update_fields=[
                "statut",
                "date_modification"
            ]
        )

        # Historique.
        Historique.objects.create(
            courrier=courrier,
            utilisateur=utilisateur_metier,
            action="DEMANDE_CLOTURE",
            ancienne_valeur=ancien_statut,
            nouvelle_valeur="EN_ATTENTE_CLOTURE",
            date_action=maintenant
        )

    messages.success(
        request,
        "Votre demande de clôture a été envoyée au trésorier."
    )

    return redirect(
        "core:module",
        module="clotures"
    )


# ============================================================
# VALIDER OU REFUSER UNE CLOTURE
# TRESORIER UNIQUEMENT
# ============================================================

@login_required
@require_POST
def traiter_demande_cloture(request, demande_id):

    utilisateur_metier, role = obtenir_utilisateur_metier(request)

    if not utilisateur_metier:
        messages.error(
            request,
            "Utilisateur métier introuvable."
        )
        return redirect("login")

    if role != "TRESORIER":
        return HttpResponseForbidden(
            "Seul le trésorier peut traiter les demandes de clôture."
        )

    action = request.POST.get("action", "").strip()
    motif_refus = request.POST.get("motif", "").strip()

    if action not in ("valider", "refuser"):

        messages.error(
            request,
            "Action invalide."
        )

        return redirect(
            "core:module",
            module="clotures"
        )

    if action == "refuser" and not motif_refus:

        messages.error(
            request,
            "Le motif du refus est obligatoire."
        )

        return redirect(
            "core:module",
            module="clotures"
        )

    with transaction.atomic():

        demande = get_object_or_404(
            DemandeCloture.objects.select_for_update(),
            pk=demande_id
        )

        if demande.decision != "EN_ATTENTE":

            messages.warning(
                request,
                "Cette demande a déjà été traitée."
            )

            return redirect(
                "core:module",
                module="clotures"
            )

        courrier = get_object_or_404(
            Courrier.objects.select_for_update(),
            pk=demande.courrier_id
        )

        if courrier.statut != "EN_ATTENTE_CLOTURE":

            messages.error(
                request,
                "Le statut actuel du courrier ne permet pas cette décision."
            )

            return redirect(
                "core:module",
                module="clotures"
            )

        maintenant = timezone.now()

        ancien_statut = courrier.statut
        ancienne_decision = demande.decision
        ancien_motif = demande.motif or ""

        demande.valideur = utilisateur_metier
        demande.date_decision = maintenant

        if action == "valider":

            demande.decision = "VALIDEE"

            nouveau_statut = "CLOTURE"

            action_historique = "CLOTURE_VALIDEE"

            message = "La demande de clôture a été validée."

        else:

            demande.decision = "REFUSEE"

            # Conservation du motif initial de l'agent.
            demande.motif = (
                f"{ancien_motif}\n\nMotif du refus : {motif_refus}"
            ).strip()

            nouveau_statut = "TRAITE"

            action_historique = "CLOTURE_REFUSEE"

            message = "La demande de clôture a été refusée."

        # Mise à jour du courrier.
        courrier.statut = nouveau_statut
        courrier.date_modification = maintenant

        demande.save(
            update_fields=[
                "decision",
                "valideur",
                "date_decision",
                "motif"
            ]
        )

        courrier.save(
            update_fields=[
                "statut",
                "date_modification"
            ]
        )

        # Enregistrement de l'historique.
        Historique.objects.create(
            courrier=courrier,
            utilisateur=utilisateur_metier,
            action=action_historique,
            ancienne_valeur=(
                f"Décision : {ancienne_decision} | "
                f"Statut : {ancien_statut}"
            ),
            nouvelle_valeur=(
                f"Décision : {demande.decision} | "
                f"Statut : {nouveau_statut}"
            ),
            date_action=maintenant
        )

    messages.success(
        request,
        message
    )

    return redirect(
        "core:module",
        module="clotures"
    )


# ============================================================
# MARQUER UNE NOTIFICATION COMME LUE
# ============================================================

@login_required
@require_POST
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

    notification.lue = True

    notification.save(
        update_fields=["lue"]
    )

    messages.success(
        request,
        "Notification marquée comme lue."
    )

    return redirect(
        "core:module",
        module="notifications"
    )


# ============================================================
# SUPPRIMER UNE NOTIFICATION
# ============================================================

@login_required
@require_POST
def supprimer_notification(request, notification_id):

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

    notification.delete()

    messages.success(
        request,
        "Notification supprimée avec succès."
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


# ============================================================
# ANCIENNE ROUTE DES TRANSMISSIONS
# CONSERVEE POUR COMPATIBILITE
# ============================================================

@login_required
def liste_transmissions(request):

    return module_view(
        request,
        "transmissions"
    )


@login_required
@require_POST
def supprimer_transmission(request, id):
    # Vérifier le rôle de l'utilisateur connecté
    role = request.session.get('role')

    if role != 'TG':
        messages.error(
            request,
            "Vous n'avez pas l'autorisation de supprimer cette transmission."
        )
        return redirect('core:module', module='transmissions')

    transmission = get_object_or_404(Transmission, id=id)

    try:
        transmission.delete()

        messages.success(
            request,
            "La transmission a été supprimée avec succès."
        )

    except Exception:
        messages.error(
            request,
            "Impossible de supprimer cette transmission."
        )

    return redirect('core:module', module='transmissions')



@login_required
@require_http_methods(["GET", "POST"])
def modifier_transmission(request, id):

    role = request.session.get('role')

    if role != 'TG':
        messages.error(
            request,
            "Vous n'avez pas l'autorisation de modifier cette transmission."
        )
        return redirect('core:module', module='transmissions')

    transmission = get_object_or_404(Transmission, id=id)

    if request.method == 'POST':
        destinataire_id = request.POST.get('destinataire')
        statut = request.POST.get('statut')
        observation = request.POST.get('observation', '').strip()

        destinataire = get_object_or_404(
            Utilisateur,
            id=destinataire_id,
            actif=True
        )

        if not statut:
            messages.error(request, "Veuillez sélectionner un statut.")
            return redirect(
                'core:modifier_transmission',
                id=transmission.id
            )

        transmission.destinataire = destinataire
        transmission.statut = statut
        transmission.observation = observation

        transmission.save()

        messages.success(
            request,
            "La transmission a été modifiée avec succès."
        )

        return redirect('core:module', module='transmissions')

    utilisateurs = Utilisateur.objects.filter(actif=True)

    context = {
        'transmission': transmission,
        'utilisateurs': utilisateurs,
    }

    return render(
        request,
        'core/modifier_transmission.html',
        context
    )
# ============================================================
# COMPTEUR DES NOTIFICATIONS NON LUES
# ============================================================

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
# ============================================================
# LISTE DES ARCHIVES
# ============================================================

@login_required
def liste_archives(request):

    # 1. Récupération des archives
    archives_base = Archive.objects.select_related(
        "courrier",
        "courrier__service"
    ).order_by(
        "-date_archivage",
        "-id"
    )

    archives = archives_base

    # 2. Paramètres de recherche
    recherche = request.GET.get("q", "").strip()
    date_debut = request.GET.get("date_debut", "").strip()
    date_fin = request.GET.get("date_fin", "").strip()

    # 3. Recherche
    if recherche:
        archives = archives.filter(
            Q(reference_archive__icontains=recherche)
            | Q(courrier__reference__icontains=recherche)
            | Q(courrier__objet__icontains=recherche)
            | Q(emplacement__icontains=recherche)
        )

    # 4. Filtrage par dates
    debut = parse_date(date_debut) if date_debut else None
    fin = parse_date(date_fin) if date_fin else None

    if debut:
        archives = archives.filter(
            date_archivage__gte=debut
        )

    if fin:
        archives = archives.filter(
            date_archivage__lte=fin
        )

    # 5. Statistiques générales
    aujourd_hui = timezone.localdate()

    total_archives = archives_base.count()

    archives_mois = archives_base.filter(
        date_archivage__year=aujourd_hui.year,
        date_archivage__month=aujourd_hui.month
    ).count()
    total_resultats = archives.count()
    # 6. Pagination
    paginator = Paginator(archives, 10)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    # 7. Contexte
    context = {
        "archives": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,

        "total_archives": total_archives,
        "archives_mois": archives_mois,

        "recherche": recherche,
        "date_debut": date_debut,
        "date_fin": date_fin,
        "total_resultats": total_resultats,
    }

    return render(
        request,
        "core/modules/archivages.html",
        context
    )