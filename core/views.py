
import unicodedata

from django.views.decorators.http import require_http_methods, require_POST
from django.shortcuts import render, redirect, get_object_or_404
from django.http import Http404, HttpResponseForbidden, JsonResponse
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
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
# NORMALISATION DES ROLES
# ============================================================

def normaliser_role(role):
    """
    Supprime les accents, espaces, tirets et différences
    entre majuscules et minuscules.

    Exemples :
    TG                  -> TG
    TRESORIER           -> TRESORIER
    Trésorier Général   -> TRESORIERGENERAL
    TRÉSORIER GÉNÉRAL   -> TRESORIERGENERAL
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


# ============================================================
# CORRESPONDANCE DES ROLES
# ============================================================

# TG, TRESORIER et TRESORIER GENERAL représentent
# exactement le même rôle dans OPTresor.

CORRESPONDANCE_ROLES = {

    # TRESORIER GENERAL
    "TG": "TRESORIER",
    "TRESORIER": "TRESORIER",
    "TRESORIERGENERAL": "TRESORIER",

    # ACCUEIL
    "ACCUEIL": "ACCUEIL",

    # AGENT
    "AGENT": "AGENT",
}


# ============================================================
# IDENTIFICATION DE L'UTILISATEUR METIER
# ============================================================

def obtenir_utilisateur_metier(request):
    """
    Identifie le compte métier associé au compte Django.

    Les rôles TG, TRESORIER et Trésorier général
    sont tous reconnus comme TRESORIER.

    La recherche du compte métier accepte les différences :
    - majuscules/minuscules ;
    - accents ;
    - espaces ;
    - tirets.
    """

    if not request.user.is_authenticated:
        return None, None

    try:
        profil = request.user.profile
        role_brut = profil.role

    except Exception:
        return None, None

    # Normalisation du rôle du profil Django
    role_normalise = normaliser_role(role_brut)

    # Correspondance avec le rôle métier
    role = CORRESPONDANCE_ROLES.get(role_normalise)

    if not role:
        return None, None

    # Retrouver le compte métier correspondant
    # sans dépendre de la casse ou des accents du rôle.
    utilisateurs = Utilisateur.objects.filter(
        username=request.user.username,
        actif=True,
    ).order_by("pk")

    utilisateur_metier = None

    for utilisateur in utilisateurs:

        role_base = normaliser_role(utilisateur.role)

        role_base = CORRESPONDANCE_ROLES.get(role_base)

        if role_base == role:

            utilisateur_metier = utilisateur
            break

    if not utilisateur_metier:
        return None, None

    return utilisateur_metier, role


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

        return redirect("accounts:login")

    context["role_utilisateur"] = role_utilisateur
    context["utilisateur_metier"] = utilisateur_metier

    # ========================================================
    # MODULE : AFFECTATIONS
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

        service_filtre = request.GET.get("service", "").strip()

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
    # MODULE : TRANSMISSIONS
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

        statut_filtre = request.GET.get("statut", "").strip()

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

            "peut_modifier_transmission": role_utilisateur == "TRESORIER",
            "peut_supprimer_transmission": role_utilisateur == "TRESORIER",
        })

    # ========================================================
    # MODULE : CLOTURES
    # ========================================================

    elif module == "clotures":

        if role_utilisateur not in (
            "TRESORIER",
            "ACCUEIL",
            "AGENT"
        ):
            return HttpResponseForbidden(
                "Vous n'avez pas accès à ce module."
            )

        demandes_base = DemandeCloture.objects.select_related(
            "courrier",
            "demandeur",
            "valideur"
        )

        # FILTRAGE SELON LE ROLE

        if role_utilisateur == "ACCUEIL":

            demandes_base = demandes_base.filter(
                courrier__enregistre_par=utilisateur_metier
            )

        elif role_utilisateur == "AGENT":

            demandes_base = demandes_base.filter(
                courrier__affectation__agent=utilisateur_metier
            ).distinct()

        # STATISTIQUES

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

        # RECHERCHE

        recherche = request.GET.get("q", "").strip()

        demandes = demandes_base

        if recherche:

            demandes = demandes.filter(
                Q(courrier__reference__icontains=recherche)
                | Q(courrier__objet__icontains=recherche)
                | Q(demandeur__nom__icontains=recherche)
                | Q(demandeur__prenom__icontains=recherche)
            )

        # FILTRE PAR DECISION

        decision = request.GET.get("decision", "").strip()

        decisions_valides = [
            "EN_ATTENTE",
            "VALIDEE",
            "REFUSEE"
        ]

        if decision in decisions_valides:

            demandes = demandes.filter(
                decision=decision
            )

        demandes = demandes.order_by(
            "-date_demande",
            "-id"
        )

        # COURRIERS A CLOTURER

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

        # COURRIERS DE L'ACCUEIL

        courriers_accueil = Courrier.objects.none()

        if role_utilisateur == "ACCUEIL":

            courriers_accueil = Courrier.objects.filter(
                enregistre_par=utilisateur_metier
            ).select_related(
                "service"
            ).order_by(
                "-date_enregistrement"
            )

        # PAGINATION

        paginator = Paginator(demandes, 10)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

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

            "peut_demander_cloture": role_utilisateur == "AGENT",
            "peut_valider_cloture": role_utilisateur == "TRESORIER",
            "peut_consulter_toutes_clotures": role_utilisateur == "TRESORIER",
        })

    # ========================================================
    # MODULE : NOTIFICATIONS
    # ========================================================

    elif module == "notifications":

        # Chaque utilisateur voit les notifications
        # destinées à son compte métier.
        #
        # TG, TRESORIER et Trésorier général
        # arrivent tous ici avec le rôle TRESORIER.

        notifications = Notification.objects.filter(
            utilisateur=utilisateur_metier
        ).select_related(
            "courrier"
        ).order_by(
            "-date_creation"
        )

        nombre_non_lues = notifications.filter(
            lue=False
        ).count()

        paginator = Paginator(notifications, 10)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

        context.update({

            "notifications": page_obj,
            "page_obj": page_obj,
            "paginator": paginator,

            "nombre_non_lues": nombre_non_lues,

        })

    # ========================================================
    # MODULE : HISTORIQUE
    # ========================================================

    elif module == "historique":

        historiques_base = Historique.objects.select_related(
            "courrier",
            "utilisateur"
        )

        if role_utilisateur == "ACCUEIL":

            historiques_base = historiques_base.filter(
                courrier__enregistre_par=utilisateur_metier
            )

        elif role_utilisateur == "AGENT":

            historiques_base = historiques_base.filter(
                courrier__affectation__agent=utilisateur_metier
            ).distinct()

        # Le trésorier consulte tous les historiques.

        recherche = request.GET.get("q", "").strip()

        historiques = historiques_base

        if recherche:

            historiques = historiques.filter(
                Q(courrier__reference__icontains=recherche)
                | Q(courrier__objet__icontains=recherche)
                | Q(utilisateur__nom__icontains=recherche)
                | Q(utilisateur__prenom__icontains=recherche)
                | Q(action__icontains=recherche)
            )

        total_historiques = historiques_base.count()

        historiques = historiques.order_by(
            "-date_action",
            "-id"
        )

        paginator = Paginator(historiques, 15)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

        context.update({

            "historiques": page_obj,
            "page_obj": page_obj,
            "paginator": paginator,

            "total_historiques": total_historiques,
            "recherche": recherche,

        })

    # ========================================================
    # MODULE : ARCHIVAGES
    # TRESORIER UNIQUEMENT
    # ========================================================

    elif module == "archivages":

        if role_utilisateur != "TRESORIER":

            return HttpResponseForbidden(
                "Seul le Trésorier Général peut consulter les archives."
            )

        archives_base = Archive.objects.select_related(
            "courrier",
            "courrier__service"
        ).order_by(
            "-date_archivage",
            "-id"
        )

        archives = archives_base

        recherche = request.GET.get("q", "").strip()
        date_debut = request.GET.get("date_debut", "").strip()
        date_fin = request.GET.get("date_fin", "").strip()

        if recherche:

            archives = archives.filter(
                Q(reference_archive__icontains=recherche)
                | Q(courrier__reference__icontains=recherche)
                | Q(courrier__objet__icontains=recherche)
                | Q(emplacement__icontains=recherche)
            )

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

        aujourd_hui = timezone.localdate()

        total_archives = archives_base.count()

        archives_mois = archives_base.filter(
            date_archivage__year=aujourd_hui.year,
            date_archivage__month=aujourd_hui.month
        ).count()

        total_resultats = archives.count()

        paginator = Paginator(archives, 10)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

        context.update({

            "archives": page_obj.object_list,
            "page_obj": page_obj,
            "paginator": paginator,

            "total_archives": total_archives,
            "archives_mois": archives_mois,

            "total_resultats": total_resultats,

            "recherche": recherche,
            "date_debut": date_debut,
            "date_fin": date_fin,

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

        return redirect("accounts:login")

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

        affectation = Affectation.objects.filter(
            courrier=courrier,
            agent=utilisateur_metier,
            date_fin__isnull=True
        ).first()

        if not affectation:

            return HttpResponseForbidden(
                "Ce courrier ne vous est pas affecté actuellement."
            )

        if courrier.statut != "TRAITE":

            messages.error(
                request,
                "Le courrier doit être traité avant de demander sa clôture."
            )

            return redirect(
                "core:module",
                module="clotures"
            )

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

        DemandeCloture.objects.create(
            courrier=courrier,
            demandeur=utilisateur_metier,
            decision="EN_ATTENTE",
            date_demande=maintenant,
            motif=motif or None
        )

        courrier.statut = "EN_ATTENTE_CLOTURE"
        courrier.date_modification = maintenant

        courrier.save(
            update_fields=[
                "statut",
                "date_modification"
            ]
        )

        Historique.objects.create(
            courrier=courrier,
            utilisateur=utilisateur_metier,
            action="DEMANDE_CLOTURE",
            ancienne_valeur=ancien_statut,
            nouvelle_valeur="EN_ATTENTE_CLOTURE",
            date_action=maintenant
        )

        # Notification aux trésoriers actifs
        tresoriers = Utilisateur.objects.filter(
            actif=True
        )

        for tresorier in tresoriers:

            if CORRESPONDANCE_ROLES.get(
                normaliser_role(tresorier.role)
            ) == "TRESORIER":

                Notification.objects.create(
                    utilisateur=tresorier,
                    courrier=courrier,
                    type="TRANSMISSION",
                    message=(
                        f"L'agent {utilisateur_metier.prenom} "
                        f"{utilisateur_metier.nom} a demandé "
                        f"la clôture du courrier "
                        f"{courrier.reference}."
                    )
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

        return redirect("accounts:login")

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

            demande.motif = (
                f"{ancien_motif}\n\nMotif du refus : {motif_refus}"
            ).strip()

            nouveau_statut = "TRAITE"

            action_historique = "CLOTURE_REFUSEE"

            message = "La demande de clôture a été refusée."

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

        # Informer le demandeur de la décision
        Notification.objects.create(
            utilisateur=demande.demandeur,
            courrier=courrier,
            type="TRANSMISSION",
            message=(
                f"La demande de clôture du courrier "
                f"{courrier.reference} a été "
                f"{'validée' if action == 'valider' else 'refusée'}."
            )
        )

    messages.success(request, message)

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

    utilisateur_metier, role = obtenir_utilisateur_metier(request)

    if not utilisateur_metier:

        messages.error(
            request,
            "Utilisateur métier introuvable."
        )

        return redirect("accounts:login")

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

    utilisateur_metier, role = obtenir_utilisateur_metier(request)

    if not utilisateur_metier:

        messages.error(
            request,
            "Utilisateur métier introuvable."
        )

        return redirect("accounts:login")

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
# LISTE DES NOTIFICATIONS
# ============================================================

@login_required
def liste_notifications(request):

    return module_view(
        request,
        "notifications"
    )


# ============================================================
# ANCIENNE ROUTE DES TRANSMISSIONS
# ============================================================

@login_required
def liste_transmissions(request):

    return module_view(
        request,
        "transmissions"
    )


# ============================================================
# SUPPRIMER UNE TRANSMISSION
# TRESORIER UNIQUEMENT
# ============================================================

@login_required
@require_POST
def supprimer_transmission(request, id):

    utilisateur_metier, role = obtenir_utilisateur_metier(request)

    if not utilisateur_metier:

        messages.error(
            request,
            "Utilisateur métier introuvable."
        )

        return redirect("accounts:login")

    if role != "TRESORIER":

        return HttpResponseForbidden(
            "Seul le Trésorier Général peut supprimer une transmission."
        )

    transmission = get_object_or_404(
        Transmission,
        pk=id
    )

    try:

        with transaction.atomic():

            transmission.delete()

        messages.success(
            request,
            "La transmission a été supprimée avec succès."
        )

    except Exception as erreur:

        messages.error(
            request,
            f"Impossible de supprimer cette transmission : {erreur}"
        )

    return redirect(
        "core:module",
        module="transmissions"
    )


# ============================================================
# MODIFIER UNE TRANSMISSION
# TRESORIER UNIQUEMENT
# ============================================================

@login_required
@require_http_methods(["GET", "POST"])
def modifier_transmission(request, id):

    utilisateur_metier, role = obtenir_utilisateur_metier(request)

    if not utilisateur_metier:

        messages.error(
            request,
            "Utilisateur métier introuvable."
        )

        return redirect("accounts:login")

    if role != "TRESORIER":

        return HttpResponseForbidden(
            "Vous n'avez pas l'autorisation de modifier cette transmission."
        )

    transmission = get_object_or_404(
        Transmission.objects.select_related(
            "courrier",
            "expediteur",
            "destinataire"
        ),
        pk=id
    )

    utilisateurs = Utilisateur.objects.filter(
        actif=True
    ).order_by(
        "nom",
        "prenom"
    )

    if request.method == "POST":

        destinataire_id = request.POST.get("destinataire")
        observation = request.POST.get("observation", "").strip()

        if not destinataire_id:

            messages.error(
                request,
                "Veuillez sélectionner un destinataire."
            )

        else:

            destinataire = get_object_or_404(
                Utilisateur,
                pk=destinataire_id,
                actif=True
            )

            transmission.destinataire = destinataire
            transmission.observation = observation

            transmission.save(
                update_fields=[
                    "destinataire",
                    "observation"
                ]
            )

            messages.success(
                request,
                "La transmission a été modifiée avec succès."
            )

            return redirect(
                "core:module",
                module="transmissions"
            )

    context = {
        "transmission": transmission,
        "utilisateurs": utilisateurs,
        "role_utilisateur": role,
        "utilisateur_metier": utilisateur_metier,
    }

    return render(
        request,
        "core/modifier_transmission.html",
        context
    )


# ============================================================
# COMPTEUR DES NOTIFICATIONS NON LUES
# ============================================================

@login_required
def compteur_notifications(request):

    utilisateur_metier, role = obtenir_utilisateur_metier(request)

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
# ROUTE COMPATIBLE AVEC L'ANCIENNE URL
# ============================================================

@login_required
def liste_archives(request):

    return module_view(
        request,
        "archivages"
    )


# ============================================================
# OUTIL : VERIFIER LE ROLE TRESORIER
# ============================================================

def verifier_tresorier(request):

    utilisateur_metier, role = obtenir_utilisateur_metier(request)

    if not utilisateur_metier:
        return None, None

    if role != "TRESORIER":
        return utilisateur_metier, None

    return utilisateur_metier, role


# ============================================================
# VOIR UN COURRIER ARCHIVE
# ============================================================

@login_required
def voir_archive(request, id):

    utilisateur, role = obtenir_utilisateur_metier(request)

    if not utilisateur:
        return redirect("accounts:login")

    if role != "TRESORIER":

        return HttpResponseForbidden(
            "Seul le Trésorier Général peut consulter les archives."
        )

    archive = get_object_or_404(
        Archive.objects.select_related(
            "courrier",
            "courrier__service",
            "courrier__enregistre_par"
        ),
        pk=id
    )

    return redirect(
        "courriers:detail",
        id=archive.courrier_id
    )


# ============================================================
# RESTAURER UNE ARCHIVE
# TRESORIER UNIQUEMENT
# ============================================================

@login_required
@require_POST
def restaurer_archive(request, id):

    utilisateur, role = obtenir_utilisateur_metier(request)

    if not utilisateur:
        return redirect("accounts:login")

    if role != "TRESORIER":

        return HttpResponseForbidden(
            "Seul le Trésorier Général peut restaurer une archive."
        )

    with transaction.atomic():

        archive = get_object_or_404(
            Archive.objects.select_for_update(),
            pk=id
        )

        courrier = get_object_or_404(
            Courrier.objects.select_for_update(),
            pk=archive.courrier_id
        )

        ancien_emplacement = archive.emplacement
        ancienne_reference = archive.reference_archive

        maintenant = timezone.now()

        courrier.statut = "CLOTURE"
        courrier.date_modification = maintenant

        courrier.save(
            update_fields=[
                "statut",
                "date_modification"
            ]
        )

        archive.delete()

        Historique.objects.create(
            courrier=courrier,
            utilisateur=utilisateur,
            action="ARCHIVE_RESTAUREE",
            ancienne_valeur=(
                f"Archive : {ancienne_reference or '-'} | "
                f"Emplacement : {ancien_emplacement}"
            ),
            nouvelle_valeur="Courrier restauré - Statut CLOTURE",
            date_action=maintenant
        )

    messages.success(
        request,
        f"Le courrier {courrier.reference} a été restauré avec succès."
    )

    return redirect(
        "core:module",
        module="archivages"
    )


# ============================================================
# SUPPRIMER UNE ARCHIVE
# TRESORIER UNIQUEMENT
# ============================================================

@login_required
@require_POST
def supprimer_archive(request, id):

    utilisateur, role = obtenir_utilisateur_metier(request)

    if not utilisateur:
        return redirect("accounts:login")

    if role != "TRESORIER":

        return HttpResponseForbidden(
            "Seul le Trésorier Général peut supprimer une archive."
        )

    with transaction.atomic():

        archive = get_object_or_404(
            Archive.objects.select_for_update(),
            pk=id
        )

        courrier = archive.courrier

        reference_courrier = courrier.reference
        reference_archive = archive.reference_archive

        maintenant = timezone.now()

        Historique.objects.create(
            courrier=courrier,
            utilisateur=utilisateur,
            action="ARCHIVE_SUPPRIMEE",
            ancienne_valeur=(
                f"Archive : {reference_archive or '-'}"
            ),
            nouvelle_valeur="Enregistrement d'archive supprimé",
            date_action=maintenant
        )

        # Le courrier original est conservé.
        archive.delete()

    messages.success(
        request,
        f"L'archive du courrier {reference_courrier} a été supprimée. "
        "Le courrier original est conservé."
    )

    return redirect(
        "core:module",
        module="archivages"
    )
def obtenir_tresoriers_actifs():
    """
    Retourne tous les trésoriers actifs,
    quelle que soit l'écriture de leur rôle.
    """

    tresoriers = []

    utilisateurs = Utilisateur.objects.filter(
        actif=True
    )

    for utilisateur in utilisateurs:

        role_normalise = normaliser_role(utilisateur.role)

        role_metier = CORRESPONDANCE_ROLES.get(role_normalise)

        if role_metier == "TRESORIER":
            tresoriers.append(utilisateur)

    return tresoriers