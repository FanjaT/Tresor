# courriers/views.py

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction, connection
from django.db.models import Q, Count
from django.utils import timezone
from django.http import HttpResponseForbidden

from accounts.models import UserProfile

from core.models import (
    Utilisateur,
    Courrier,
    Affectation,
    Transmission,
    DemandeCloture,
    Historique,
    Archive,
    Notification,
)


# ============================================================
# CONSTANTES
# ============================================================

ROLE_TRESORIER = "TRESORIER"
ROLE_ACCUEIL = "ACCUEIL"
ROLE_AGENT = "AGENT"

STATUT_ENREGISTRE = "ENREGISTRE"
STATUT_AFFECTE = "AFFECTE"
STATUT_EN_COURS = "EN_COURS"
STATUT_TRAITE = "TRAITE"
STATUT_EN_ATTENTE_CLOTURE = "EN_ATTENTE_CLOTURE"
STATUT_CLOTURE = "CLOTURE"
STATUT_ARCHIVE = "ARCHIVE"

DECISION_EN_ATTENTE = "EN_ATTENTE"
DECISION_VALIDEE = "VALIDEE"
DECISION_REFUSEE = "REFUSEE"


# ============================================================
# OUTILS UTILISATEUR ET RÔLES
# ============================================================

def obtenir_utilisateur_metier(request):
    """
    Récupère l'utilisateur métier correspondant au compte Django.

    Le rôle TG du profil Django correspond au rôle TRESORIER
    dans la table Utilisateur.
    """

    if not request.user.is_authenticated:
        return None

    utilisateur = Utilisateur.objects.filter(
        username=request.user.username,
        actif=True
    ).first()

    return utilisateur


def obtenir_role(request):
    """
    Récupère le rôle depuis UserProfile.
    Si le profil n'est pas disponible, utilise le rôle métier.
    """

    if not request.user.is_authenticated:
        return None

    profil = UserProfile.objects.filter(
        user=request.user
    ).first()

    if profil:
        role = profil.role

        if role == "TG":
            return ROLE_TRESORIER

        if role == "TRESORIER":
            return ROLE_TRESORIER

        if role == "ACCUEIL":
            return ROLE_ACCUEIL

        if role == "AGENT":
            return ROLE_AGENT

    utilisateur = obtenir_utilisateur_metier(request)

    if utilisateur:
        return utilisateur.role

    return None


def utilisateur_obligatoire(request):
    """
    Retourne l'utilisateur métier ou None.
    """

    utilisateur = obtenir_utilisateur_metier(request)

    if not utilisateur:
        messages.error(
            request,
            "Votre compte ne possède pas de profil métier actif."
        )

    return utilisateur


def est_tresorier(request):
    return obtenir_role(request) == ROLE_TRESORIER


def est_accueil(request):
    return obtenir_role(request) == ROLE_ACCUEIL


def est_agent(request):
    return obtenir_role(request) == ROLE_AGENT


def acces_interdit(request):
    messages.error(
        request,
        "Vous n'avez pas l'autorisation d'effectuer cette action."
    )
    return redirect("courriers:liste")


def redirection_liste():
    return redirect("courriers:liste")


# ============================================================
# HISTORIQUE ET NOTIFICATIONS
# ============================================================

def enregistrer_historique(
    courrier,
    utilisateur,
    action,
    ancienne_valeur=None,
    nouvelle_valeur=None
):
    """
    Enregistre une action dans la table Historique.
    """

    Historique.objects.create(
        courrier=courrier,
        utilisateur=utilisateur,
        action=action,
        ancienne_valeur=ancienne_valeur,
        nouvelle_valeur=nouvelle_valeur,
        date_action=timezone.now()
    )


def notifier(
    utilisateur,
    message,
    courrier=None,
    type_notification=None
):
    """
    Crée une notification pour un utilisateur.
    """

    if not utilisateur:
        return

    Notification.objects.create(
        utilisateur=utilisateur,
        courrier=courrier,
        message=message,
        type=type_notification,
        lue=False,
        date_creation=timezone.now()
    )


def notifier_tresoriers(message, courrier=None, type_notification=None):
    """
    Envoie une notification à tous les utilisateurs métier
    ayant le rôle TRESORIER.
    """

    tresoriers = Utilisateur.objects.filter(
        role=ROLE_TRESORIER,
        actif=True
    )

    for tresorier in tresoriers:
        notifier(
            utilisateur=tresorier,
            message=message,
            courrier=courrier,
            type_notification=type_notification
        )


# ============================================================
# CONTRÔLE D'ACCÈS AUX COURRIERS
# ============================================================

def courrier_accessible(courrier, utilisateur, role):
    """
    Vérifie si l'utilisateur a le droit de consulter le courrier.
    """

    if not utilisateur:
        return False

    if role == ROLE_TRESORIER:
        return True

    if role == ROLE_ACCUEIL:
        return courrier.enregistre_par_id == utilisateur.id

    if role == ROLE_AGENT:
        affectation = Affectation.objects.filter(
            courrier=courrier,
            agent=utilisateur
        ).first()

        return affectation is not None

    return False


def obtenir_courriers_role(utilisateur, role):
    """
    Retourne les courriers accessibles selon le rôle.
    """

    courriers = Courrier.objects.all()

    if role == ROLE_TRESORIER:
        return courriers

    if role == ROLE_ACCUEIL:
        return courriers.filter(
            enregistre_par=utilisateur
        )

    if role == ROLE_AGENT:
        return courriers.filter(
            affectation__agent=utilisateur
        )

    return Courrier.objects.none()


# ============================================================
# TRANSMISSION D'UN COURRIER
# ============================================================

def transmettre_courrier(
    courrier,
    expediteur,
    destinataire,
    observation=None
):
    """
    Crée une transmission entre deux utilisateurs métier.
    """

    transmission = Transmission.objects.create(
        courrier=courrier,
        expediteur=expediteur,
        destinataire=destinataire,
        date_transmission=timezone.now(),
        statut="ENVOYE",
        observation=observation
    )

    notifier(
        utilisateur=destinataire,
        courrier=courrier,
        message=(
            f"Le courrier {courrier.reference} vous a été transmis."
        ),
        type_notification="TRANSMISSION"
    )

    return transmission


# ============================================================
# DONNÉES COMPLÉMENTAIRES POUR L'AFFICHAGE
# ============================================================

def preparer_courriers_affichage(courriers):
    """
    Ajoute aux courriers les informations utiles aux templates :
    agent actuel, demande de clôture, archive et transmissions.
    """

    for courrier in courriers:

        affectation_active = Affectation.objects.filter(
            courrier=courrier,
            date_fin__isnull=True
        ).select_related("agent").first()

        courrier.agent_actuel = (
            affectation_active.agent
            if affectation_active
            else None
        )

        courrier.affectation_active = affectation_active

        courrier.demande_cloture = DemandeCloture.objects.filter(
            courrier=courrier
        ).select_related(
            "demandeur",
            "valideur"
        ).first()

        courrier.archive = Archive.objects.filter(
            courrier=courrier
        ).first()

        courrier.transmission_tg = Transmission.objects.filter(
            courrier=courrier,
            destinataire__role=ROLE_TRESORIER
        ).order_by("-date_transmission").first()

        courrier.transmission_agent = None

        if affectation_active:
            courrier.transmission_agent = Transmission.objects.filter(
                courrier=courrier,
                destinataire=affectation_active.agent
            ).order_by("-date_transmission").first()

        courrier.transmission_tg_statut = (
            courrier.transmission_tg.statut
            if courrier.transmission_tg
            else None
        )

        courrier.transmission_agent_statut = (
            courrier.transmission_agent.statut
            if courrier.transmission_agent
            else None
        )

        courrier.recu_par_tg = (
            courrier.transmission_tg is not None
            and courrier.transmission_tg.statut == "RECU"
        )

        courrier.recu_par_agent = (
            courrier.transmission_agent is not None
            and courrier.transmission_agent.statut == "RECU"
        )

    return courriers


# ============================================================
# LISTE PRINCIPALE DES COURRIERS
# ============================================================

@login_required
def liste_courriers(request):

    utilisateur = utilisateur_obligatoire(request)

    if not utilisateur:
        return redirect("login")

    role = obtenir_role(request)

    if role not in [
        ROLE_TRESORIER,
        ROLE_ACCUEIL,
        ROLE_AGENT
    ]:
        return HttpResponseForbidden(
            "Accès non autorisé."
        )

    # ========================================================
    # TRAITEMENT DES FORMULAIRES POST
    # ========================================================

    if request.method == "POST":

        action = request.POST.get("action")

        # ----------------------------------------------------
        # 1. CRÉER UN COURRIER : ACCUEIL
        # ----------------------------------------------------

        if action == "creer":

            if role != ROLE_ACCUEIL:
                return acces_interdit(request)

            reference = None

            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT generer_reference(%s)",
                        [timezone.localdate().year]
                    )
                    resultat = cursor.fetchone()

                    if resultat:
                        reference = resultat[0]

                if not reference:
                    messages.error(
                        request,
                        "Impossible de générer la référence du courrier."
                    )
                    return redirection_liste()

                with transaction.atomic():

                    courrier = Courrier.objects.create(
                        reference=reference,
                        type=request.POST.get("type", "").strip(),
                        objet=request.POST.get("objet", "").strip(),
                        description=request.POST.get(
                            "description",
                            ""
                        ).strip(),
                        date_courrier=request.POST.get(
                            "date_courrier"
                        ) or timezone.localdate(),
                        date_enregistrement=timezone.now(),
                        priorite=request.POST.get(
                            "priorite",
                            "NORMALE"
                        ),
                        statut=STATUT_ENREGISTRE,
                        expediteur_externe=request.POST.get(
                            "expediteur_externe",
                            ""
                        ).strip(),
                        destinataire_externe=request.POST.get(
                            "destinataire_externe",
                            ""
                        ).strip(),
                        mode_expedition=request.POST.get(
                            "mode_expedition",
                            ""
                        ).strip(),
                        service=utilisateur.service,
                        enregistre_par=utilisateur,
                        date_modification=timezone.now()
                    )

                    enregistrer_historique(
                        courrier=courrier,
                        utilisateur=utilisateur,
                        action="ENREGISTREMENT",
                        ancienne_valeur=None,
                        nouvelle_valeur=STATUT_ENREGISTRE
                    )

                    # Transmission du courrier au Trésorier
                    tresorier = Utilisateur.objects.filter(
                        role=ROLE_TRESORIER,
                        actif=True
                    ).first()

                    if tresorier:
                        transmettre_courrier(
                            courrier=courrier,
                            expediteur=utilisateur,
                            destinataire=tresorier,
                            observation="Transmission initiale par l'accueil."
                        )

                messages.success(
                    request,
                    f"Le courrier {reference} a été enregistré."
                )

            except Exception as erreur:
                messages.error(
                    request,
                    f"Erreur lors de l'enregistrement : {erreur}"
                )

            return redirection_liste()

        # ----------------------------------------------------
        # 2. RÉCEPTION PAR LE TRÉSORIER
        # ----------------------------------------------------

        elif action == "recevoir_tg":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                id=request.POST.get("courrier_id")
            )

            ancienne_valeur = courrier.statut

            transmission = Transmission.objects.filter(
                courrier=courrier,
                destinataire=utilisateur
            ).order_by("-date_transmission").first()

            if not transmission:
                messages.error(
                    request,
                    "Aucune transmission ne vous est destinée."
                )
                return redirection_liste()

            transmission.statut = "RECU"
            transmission.date_reception = timezone.now()
            transmission.save(
                update_fields=["statut", "date_reception"]
            )

            enregistrer_historique(
                courrier,
                utilisateur,
                "RECEPTION PAR LE TRESORIER",
                ancienne_valeur,
                ancienne_valeur
            )

            messages.success(
                request,
                "La réception du courrier a été confirmée."
            )

            return redirection_liste()

        # ----------------------------------------------------
        # 3. AFFECTER UN COURRIER À UN AGENT : TRÉSORIER
        # ----------------------------------------------------

        elif action == "affecter":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                id=request.POST.get("courrier_id")
            )

            agent = get_object_or_404(
                Utilisateur,
                id=request.POST.get("agent_id"),
                role=ROLE_AGENT,
                actif=True
            )

            ancienne_valeur = courrier.statut

            with transaction.atomic():

                Affectation.objects.update_or_create(
                    courrier=courrier,
                    defaults={
                        "agent": agent,
                        "affecte_par": utilisateur,
                        "date_affectation": timezone.now(),
                        "date_fin": None,
                        "observation": request.POST.get(
                            "observation",
                            ""
                        ).strip()
                    }
                )

                courrier.statut = STATUT_AFFECTE
                courrier.date_modification = timezone.now()
                courrier.save(
                    update_fields=[
                        "statut",
                        "date_modification"
                    ]
                )

                transmettre_courrier(
                    courrier=courrier,
                    expediteur=utilisateur,
                    destinataire=agent,
                    observation=request.POST.get(
                        "observation",
                        ""
                    ).strip()
                )

                enregistrer_historique(
                    courrier,
                    utilisateur,
                    "AFFECTATION À UN AGENT",
                    ancienne_valeur,
                    STATUT_AFFECTE
                )

            messages.success(
                request,
                f"Le courrier a été affecté à {agent.prenom} {agent.nom}."
            )

            return redirection_liste()

        # ----------------------------------------------------
        # 4. RÉCEPTION PAR L'AGENT
        # ----------------------------------------------------

        elif action == "recevoir_agent":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                id=request.POST.get("courrier_id")
            )

            affectation = Affectation.objects.filter(
                courrier=courrier,
                agent=utilisateur,
                date_fin__isnull=True
            ).first()

            if not affectation:
                messages.error(
                    request,
                    "Ce courrier ne vous est pas affecté."
                )
                return redirection_liste()

            transmission = Transmission.objects.filter(
                courrier=courrier,
                destinataire=utilisateur
            ).order_by("-date_transmission").first()

            if not transmission:
                messages.error(
                    request,
                    "Aucune transmission n'a été trouvée."
                )
                return redirection_liste()

            transmission.statut = "RECU"
            transmission.date_reception = timezone.now()
            transmission.save(
                update_fields=["statut", "date_reception"]
            )

            ancienne_valeur = courrier.statut

            if courrier.statut == STATUT_AFFECTE:
                courrier.statut = STATUT_EN_COURS
                courrier.date_modification = timezone.now()
                courrier.save(
                    update_fields=[
                        "statut",
                        "date_modification"
                    ]
                )

            enregistrer_historique(
                courrier,
                utilisateur,
                "RÉCEPTION PAR L'AGENT",
                ancienne_valeur,
                courrier.statut
            )

            messages.success(
                request,
                "Vous avez confirmé la réception du courrier."
            )

            return redirection_liste()

        # ----------------------------------------------------
        # 5. AJOUTER UNE OBSERVATION : AGENT
        # ----------------------------------------------------

        elif action == "observation":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                id=request.POST.get("courrier_id")
            )

            affectation = Affectation.objects.filter(
                courrier=courrier,
                agent=utilisateur,
                date_fin__isnull=True
            ).first()

            if not affectation:
                messages.error(
                    request,
                    "Vous ne pouvez pas ajouter une observation à ce courrier."
                )
                return redirection_liste()

            observation = request.POST.get(
                "observation",
                ""
            ).strip()

            if not observation:
                messages.error(
                    request,
                    "Veuillez saisir une observation."
                )
                return redirection_liste()

            ancienne_observation = affectation.observation or ""

            affectation.observation = observation
            affectation.save(update_fields=["observation"])

            enregistrer_historique(
                courrier,
                utilisateur,
                "AJOUT D'UNE OBSERVATION",
                ancienne_observation,
                observation
            )

            messages.success(
                request,
                "Votre observation a été enregistrée."
            )

            return redirection_liste()

        # ----------------------------------------------------
        # 6. CHANGER LE STATUT : AGENT
        # ----------------------------------------------------

        elif action == "changer_statut":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                id=request.POST.get("courrier_id")
            )

            nouveau_statut = request.POST.get("statut")

            affectation = Affectation.objects.filter(
                courrier=courrier,
                agent=utilisateur,
                date_fin__isnull=True
            ).first()

            if not affectation:
                messages.error(
                    request,
                    "Ce courrier ne vous est pas affecté."
                )
                return redirection_liste()

            transitions_autorisees = {
                STATUT_EN_COURS: [STATUT_TRAITE],
            }

            if nouveau_statut not in transitions_autorisees.get(
                courrier.statut,
                []
            ):
                messages.error(
                    request,
                    "Ce changement de statut n'est pas autorisé."
                )
                return redirection_liste()

            ancienne_valeur = courrier.statut

            courrier.statut = nouveau_statut
            courrier.date_modification = timezone.now()
            courrier.save(
                update_fields=[
                    "statut",
                    "date_modification"
                ]
            )

            enregistrer_historique(
                courrier,
                utilisateur,
                "CHANGEMENT DE STATUT",
                ancienne_valeur,
                nouveau_statut
            )

            notifier_tresoriers(
                message=(
                    f"Le courrier {courrier.reference} a été traité par l'agent."
                ),
                courrier=courrier,
                type_notification="COURRIER_TRAITE"
            )

            messages.success(
                request,
                "Le statut du courrier a été mis à jour."
            )

            return redirection_liste()

        # ----------------------------------------------------
        # 7. DEMANDER LA CLÔTURE : AGENT
        # ----------------------------------------------------

        elif action == "demander_cloture":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                id=request.POST.get("courrier_id")
            )

            affectation = Affectation.objects.filter(
                courrier=courrier,
                agent=utilisateur,
                date_fin__isnull=True
            ).first()

            if not affectation:
                messages.error(
                    request,
                    "Vous ne pouvez pas demander la clôture de ce courrier."
                )
                return redirection_liste()

            if courrier.statut != STATUT_TRAITE:
                messages.error(
                    request,
                    "Le courrier doit être traité avant de demander sa clôture."
                )
                return redirection_liste()

            motif = request.POST.get("motif", "").strip()

            with transaction.atomic():

                demande, created = DemandeCloture.objects.update_or_create(
                    courrier=courrier,
                    defaults={
                        "demandeur": utilisateur,
                        "valideur": None,
                        "decision": DECISION_EN_ATTENTE,
                        "date_demande": timezone.now(),
                        "date_decision": None,
                        "motif": motif
                    }
                )

                ancienne_valeur = courrier.statut

                courrier.statut = STATUT_EN_ATTENTE_CLOTURE
                courrier.date_modification = timezone.now()
                courrier.save(
                    update_fields=[
                        "statut",
                        "date_modification"
                    ]
                )

                enregistrer_historique(
                    courrier,
                    utilisateur,
                    "DEMANDE DE CLÔTURE",
                    ancienne_valeur,
                    STATUT_EN_ATTENTE_CLOTURE
                )

                notifier_tresoriers(
                    message=(
                        f"L'agent {utilisateur.prenom} {utilisateur.nom} "
                        f"demande la clôture du courrier {courrier.reference}."
                    ),
                    courrier=courrier,
                    type_notification="DEMANDE_CLOTURE"
                )

            messages.success(
                request,
                "Votre demande de clôture a été envoyée au Trésorier."
            )

            return redirection_liste()

        # ----------------------------------------------------
        # 8. VALIDER LA CLÔTURE : TRÉSORIER
        # ----------------------------------------------------

        elif action == "valider_cloture":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                id=request.POST.get("courrier_id")
            )

            demande = get_object_or_404(
                DemandeCloture,
                courrier=courrier
            )

            if demande.decision != DECISION_EN_ATTENTE:
                messages.error(
                    request,
                    "Cette demande a déjà été traitée."
                )
                return redirection_liste()

            if courrier.statut != STATUT_EN_ATTENTE_CLOTURE:
                messages.error(
                    request,
                    "Ce courrier n'est pas en attente de clôture."
                )
                return redirection_liste()

            with transaction.atomic():

                ancienne_valeur = courrier.statut

                demande.decision = DECISION_VALIDEE
                demande.valideur = utilisateur
                demande.date_decision = timezone.now()
                demande.save(
                    update_fields=[
                        "decision",
                        "valideur",
                        "date_decision"
                    ]
                )

                # IMPORTANT :
                # La validation de clôture ne crée PAS d'archive.
                # L'archivage sera une action séparée.
                courrier.statut = STATUT_CLOTURE
                courrier.date_modification = timezone.now()
                courrier.save(
                    update_fields=[
                        "statut",
                        "date_modification"
                    ]
                )

                # Terminer l'affectation active
                affectation = Affectation.objects.filter(
                    courrier=courrier,
                    date_fin__isnull=True
                ).first()

                if affectation:
                    affectation.date_fin = timezone.now()
                    affectation.save(update_fields=["date_fin"])

                enregistrer_historique(
                    courrier,
                    utilisateur,
                    "CLÔTURE VALIDÉE",
                    ancienne_valeur,
                    STATUT_CLOTURE
                )

                notifier(
                    utilisateur=demande.demandeur,
                    courrier=courrier,
                    message=(
                        f"La demande de clôture du courrier "
                        f"{courrier.reference} a été validée."
                    ),
                    type_notification="CLOTURE_VALIDEE"
                )

            messages.success(
                request,
                "La clôture a été validée. Le courrier peut maintenant être archivé."
            )

            return redirection_liste()

        # ----------------------------------------------------
        # 9. REFUSER LA CLÔTURE : TRÉSORIER
        # ----------------------------------------------------

        elif action == "refuser_cloture":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                id=request.POST.get("courrier_id")
            )

            demande = get_object_or_404(
                DemandeCloture,
                courrier=courrier
            )

            if demande.decision != DECISION_EN_ATTENTE:
                messages.error(
                    request,
                    "Cette demande a déjà été traitée."
                )
                return redirection_liste()

            motif_refus = request.POST.get(
                "motif_refus",
                ""
            ).strip()

            if not motif_refus:
                messages.error(
                    request,
                    "Veuillez indiquer le motif du refus."
                )
                return redirection_liste()

            with transaction.atomic():

                ancienne_valeur = courrier.statut

                demande.decision = DECISION_REFUSEE
                demande.valideur = utilisateur
                demande.date_decision = timezone.now()
                demande.motif = motif_refus
                demande.save(
                    update_fields=[
                        "decision",
                        "valideur",
                        "date_decision",
                        "motif"
                    ]
                )

                # Le courrier retourne à TRAITE.
                # L'agent pourra demander une nouvelle clôture.
                courrier.statut = STATUT_TRAITE
                courrier.date_modification = timezone.now()
                courrier.save(
                    update_fields=[
                        "statut",
                        "date_modification"
                    ]
                )

                enregistrer_historique(
                    courrier,
                    utilisateur,
                    "CLÔTURE REFUSÉE",
                    ancienne_valeur,
                    STATUT_TRAITE
                )

                notifier(
                    utilisateur=demande.demandeur,
                    courrier=courrier,
                    message=(
                        f"La demande de clôture du courrier "
                        f"{courrier.reference} a été refusée. "
                        f"Motif : {motif_refus}"
                    ),
                    type_notification="CLOTURE_REFUSEE"
                )

            messages.warning(
                request,
                "La demande de clôture a été refusée."
            )

            return redirection_liste()

        # ----------------------------------------------------
        # 10. ARCHIVER UN COURRIER : TRÉSORIER
        # ----------------------------------------------------

        elif action == "archiver":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                id=request.POST.get("courrier_id")
            )

            if courrier.statut != STATUT_CLOTURE:
                messages.error(
                    request,
                    "Seul un courrier clôturé peut être archivé."
                )
                return redirection_liste()

            if Archive.objects.filter(courrier=courrier).exists():
                messages.error(
                    request,
                    "Ce courrier est déjà archivé."
                )
                return redirection_liste()

            emplacement = request.POST.get(
                "emplacement",
                ""
            ).strip()

            reference_archive = request.POST.get(
                "reference_archive",
                ""
            ).strip()

            observation_archive = request.POST.get(
                "observation",
                ""
            ).strip()

            if not emplacement:
                messages.error(
                    request,
                    "Veuillez indiquer l'emplacement physique du courrier."
                )
                return redirection_liste()

            with transaction.atomic():

                ancienne_valeur = courrier.statut

                Archive.objects.create(
                    courrier=courrier,
                    reference_archive=reference_archive or None,
                    emplacement=emplacement,
                    date_archivage=timezone.now(),
                    observation=observation_archive
                )

                courrier.statut = STATUT_ARCHIVE
                courrier.emplacement_actuel = emplacement
                courrier.date_modification = timezone.now()
                courrier.save(
                    update_fields=[
                        "statut",
                        "emplacement_actuel",
                        "date_modification"
                    ]
                )

                enregistrer_historique(
                    courrier,
                    utilisateur,
                    "ARCHIVAGE DU COURRIER",
                    ancienne_valeur,
                    STATUT_ARCHIVE
                )

            messages.success(
                request,
                f"Le courrier {courrier.reference} a été archivé."
            )

            return redirection_liste()

        else:
            messages.error(
                request,
                "Action non reconnue."
            )
            return redirection_liste()

    # ========================================================
    # AFFICHAGE GET
    # ========================================================

    courriers = obtenir_courriers_role(
        utilisateur,
        role
    ).select_related(
        "service",
        "enregistre_par"
    ).order_by("-date_enregistrement")

    # --------------------------------------------------------
    # RECHERCHE
    # --------------------------------------------------------

    recherche = request.GET.get("q", "").strip()

    if recherche:
        courriers = courriers.filter(
            Q(reference__icontains=recherche)
            | Q(objet__icontains=recherche)
            | Q(type__icontains=recherche)
            | Q(expediteur_externe__icontains=recherche)
            | Q(destinataire_externe__icontains=recherche)
        )

    # --------------------------------------------------------
    # FILTRE PAR STATUT
    # --------------------------------------------------------

    filtre_statut = request.GET.get("statut", "").strip()

    if filtre_statut:
        courriers = courriers.filter(
            statut=filtre_statut
        )

    # --------------------------------------------------------
    # FILTRE PAR TYPE
    # --------------------------------------------------------

    filtre_type = request.GET.get("type", "").strip()

    if filtre_type:
        courriers = courriers.filter(
            type=filtre_type
        )

    # --------------------------------------------------------
    # STATISTIQUES SELON LE RÔLE
    # --------------------------------------------------------

    base_statistiques = obtenir_courriers_role(
        utilisateur,
        role
    )

    statistiques = {
        "total": base_statistiques.count(),
        "enregistre": base_statistiques.filter(
            statut=STATUT_ENREGISTRE
        ).count(),
        "affecte": base_statistiques.filter(
            statut=STATUT_AFFECTE
        ).count(),
        "en_cours": base_statistiques.filter(
            statut=STATUT_EN_COURS
        ).count(),
        "traite": base_statistiques.filter(
            statut=STATUT_TRAITE
        ).count(),
        "en_attente_cloture": base_statistiques.filter(
            statut=STATUT_EN_ATTENTE_CLOTURE
        ).count(),
        "cloture": base_statistiques.filter(
            statut=STATUT_CLOTURE
        ).count(),
        "archive": base_statistiques.filter(
            statut=STATUT_ARCHIVE
        ).count(),
    }

    # --------------------------------------------------------
    # PAGINATION
    # --------------------------------------------------------

    paginator = Paginator(courriers, 10)

    page_number = request.GET.get("page")

    page_obj = paginator.get_page(page_number)

    courriers_page = preparer_courriers_affichage(
        page_obj.object_list
    )

    # --------------------------------------------------------
    # LISTE DES AGENTS POUR LE TRÉSORIER
    # --------------------------------------------------------

    agents = []

    if role == ROLE_TRESORIER:
        agents = Utilisateur.objects.filter(
            role=ROLE_AGENT,
            actif=True
        ).order_by("nom", "prenom")

    context = {
        "courriers": courriers_page,
        "page_obj": page_obj,
        "paginator": paginator,
        "agents": agents,
        "utilisateur_metier": utilisateur,
        "user_role": role,
        "statistiques": statistiques,
        "recherche": recherche,
        "filtre_statut": filtre_statut,
        "filtre_type": filtre_type,
    }

    return render(
        request,
        "courriers/liste.html",
        context
    )


# ============================================================
# DÉTAIL D'UN COURRIER
# ============================================================

@login_required
def detail_courrier(request, courrier_id):

    utilisateur = utilisateur_obligatoire(request)

    if not utilisateur:
        return redirect("login")

    role = obtenir_role(request)

    courrier = get_object_or_404(
        Courrier.objects.select_related(
            "service",
            "enregistre_par"
        ),
        id=courrier_id
    )

    if not courrier_accessible(
        courrier,
        utilisateur,
        role
    ):
        return HttpResponseForbidden(
            "Vous ne pouvez pas consulter ce courrier."
        )

    affectations = Affectation.objects.filter(
        courrier=courrier
    ).select_related(
        "agent",
        "affecte_par"
    ).order_by("-date_affectation")

    transmissions = Transmission.objects.filter(
        courrier=courrier
    ).select_related(
        "expediteur",
        "destinataire"
    ).order_by("-date_transmission")

    demande_cloture = DemandeCloture.objects.filter(
        courrier=courrier
    ).select_related(
        "demandeur",
        "valideur"
    ).first()

    archive = Archive.objects.filter(
        courrier=courrier
    ).first()

    historiques = Historique.objects.filter(
        courrier=courrier
    ).select_related(
        "utilisateur"
    ).order_by("-date_action")

    context = {
        "courrier": courrier,
        "affectations": affectations,
        "transmissions": transmissions,
        "demande_cloture": demande_cloture,
        "archive": archive,
        "historiques": historiques,
        "utilisateur_metier": utilisateur,
        "user_role": role,
    }

    return render(
        request,
        "courriers/detail.html",
        context
    )


# ============================================================
# LISTE DES DEMANDES DE CLÔTURE
# ============================================================

@login_required
def liste_clotures(request):

    utilisateur = utilisateur_obligatoire(request)

    if not utilisateur:
        return redirect("login")

    role = obtenir_role(request)

    demandes = DemandeCloture.objects.select_related(
        "courrier",
        "demandeur",
        "valideur"
    ).order_by("-date_demande")

    if role == ROLE_AGENT:
        demandes = demandes.filter(
            demandeur=utilisateur
        )

    elif role == ROLE_ACCUEIL:
        demandes = DemandeCloture.objects.none()

    elif role != ROLE_TRESORIER:
        return HttpResponseForbidden(
            "Accès non autorisé."
        )

    recherche = request.GET.get("q", "").strip()
    decision = request.GET.get("decision", "").strip()

    if recherche:
        demandes = demandes.filter(
            Q(courrier__reference__icontains=recherche)
            | Q(courrier__objet__icontains=recherche)
            | Q(demandeur__nom__icontains=recherche)
            | Q(demandeur__prenom__icontains=recherche)
        )

    if decision:
        demandes = demandes.filter(
            decision=decision
        )

    paginator = Paginator(demandes, 10)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "demandes": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "user_role": role,
        "utilisateur_metier": utilisateur,
        "recherche": recherche,
        "filtre_decision": decision,
        "total_demandes": demandes.count(),
        "demandes_en_attente": demandes.filter(
            decision=DECISION_EN_ATTENTE
        ).count(),
        "demandes_validees": demandes.filter(
            decision=DECISION_VALIDEE
        ).count(),
        "demandes_refusees": demandes.filter(
            decision=DECISION_REFUSEE
        ).count(),
    }

    return render(
        request,
        "courriers/clotures.html",
        context
    )


# ============================================================
# LISTE DES ARCHIVES
# ============================================================

@login_required
def liste_archives(request):

    utilisateur = utilisateur_obligatoire(request)

    if not utilisateur:
        return redirect("login")

    role = obtenir_role(request)

    if role != ROLE_TRESORIER:
        return HttpResponseForbidden(
            "Seul le Trésorier peut consulter les archives."
        )

    archives = Archive.objects.select_related(
        "courrier",
        "courrier__enregistre_par"
    ).order_by("-date_archivage")

    recherche = request.GET.get("q", "").strip()

    if recherche:
        archives = archives.filter(
            Q(courrier__reference__icontains=recherche)
            | Q(courrier__objet__icontains=recherche)
            | Q(reference_archive__icontains=recherche)
            | Q(emplacement__icontains=recherche)
        )

    paginator = Paginator(archives, 10)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "archives": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "recherche": recherche,
        "user_role": role,
        "utilisateur_metier": utilisateur,
        "total_archives": archives.count(),
    }

    return render(
        request,
        "courriers/archives.html",
        context
    )


# ============================================================
# LISTE DES TRANSMISSIONS
# ============================================================

@login_required
def liste_transmissions(request):

    utilisateur = utilisateur_obligatoire(request)

    if not utilisateur:
        return redirect("login")

    role = obtenir_role(request)

    transmissions = Transmission.objects.select_related(
        "courrier",
        "expediteur",
        "destinataire"
    ).order_by("-date_transmission")

    if role == ROLE_AGENT:
        transmissions = transmissions.filter(
            Q(expediteur=utilisateur)
            | Q(destinataire=utilisateur)
        )

    elif role == ROLE_ACCUEIL:
        transmissions = transmissions.filter(
            Q(expediteur=utilisateur)
            | Q(destinataire=utilisateur)
        )

    elif role != ROLE_TRESORIER:
        return HttpResponseForbidden(
            "Accès non autorisé."
        )

    recherche = request.GET.get("q", "").strip()

    if recherche:
        transmissions = transmissions.filter(
            Q(courrier__reference__icontains=recherche)
            | Q(courrier__objet__icontains=recherche)
            | Q(expediteur__nom__icontains=recherche)
            | Q(destinataire__nom__icontains=recherche)
        )

    paginator = Paginator(transmissions, 10)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "transmissions": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "recherche": recherche,
        "user_role": role,
        "utilisateur_metier": utilisateur,
    }

    return render(
        request,
        "courriers/transmissions.html",
        context
    )


# ============================================================
# LISTE DES HISTORIQUES
# ============================================================

@login_required
def liste_historiques(request):

    utilisateur = utilisateur_obligatoire(request)

    if not utilisateur:
        return redirect("login")

    role = obtenir_role(request)

    historiques = Historique.objects.select_related(
        "courrier",
        "utilisateur"
    ).order_by("-date_action")

    if role == ROLE_AGENT:
        historiques = historiques.filter(
            utilisateur=utilisateur
        )

    elif role == ROLE_ACCUEIL:
        historiques = historiques.filter(
            utilisateur=utilisateur
        )

    elif role != ROLE_TRESORIER:
        return HttpResponseForbidden(
            "Accès non autorisé."
        )

    recherche = request.GET.get("q", "").strip()

    if recherche:
        historiques = historiques.filter(
            Q(courrier__reference__icontains=recherche)
            | Q(courrier__objet__icontains=recherche)
            | Q(action__icontains=recherche)
            | Q(utilisateur__nom__icontains=recherche)
            | Q(utilisateur__prenom__icontains=recherche)
        )

    paginator = Paginator(historiques, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "historiques": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "recherche": recherche,
        "user_role": role,
        "utilisateur_metier": utilisateur,
    }

    return render(
        request,
        "courriers/historiques.html",
        context
    )