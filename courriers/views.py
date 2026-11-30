from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction, connection
from django.db.models import Q
from django.utils import timezone
from django.http import HttpResponseForbidden
from django.utils.dateparse import parse_date
from accounts.models import UserProfile
from django.db.models.deletion import ProtectedError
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

TRANSMISSION_EN_ATTENTE = "EN_ATTENTE"
TRANSMISSION_RECU = "RECU"

DECISION_EN_ATTENTE = "EN_ATTENTE"
DECISION_VALIDEE = "VALIDEE"
DECISION_REFUSEE = "REFUSEE"


# ============================================================
# UTILISATEUR ET RÔLES
# ============================================================

def obtenir_utilisateur_metier(request):
    """
    Récupère l'utilisateur correspondant au compte Django.
    """

    if not request.user.is_authenticated:
        return None

    return Utilisateur.objects.filter(
        username=request.user.username,
        actif=True
    ).first()


def obtenir_role(request):
    """
    Récupère le rôle depuis UserProfile.
    TG et TRESORIER sont traités comme le même rôle.
    """

    if not request.user.is_authenticated:
        return None

    profil = UserProfile.objects.filter(
        user=request.user
    ).first()

    if profil:
        role = profil.role

        if role in ["TG", "TRESORIER"]:
            return ROLE_TRESORIER

        if role == "ACCUEIL":
            return ROLE_ACCUEIL

        if role == "AGENT":
            return ROLE_AGENT

    utilisateur = obtenir_utilisateur_metier(request)

    if utilisateur:
        if utilisateur.role in ["TG", "TRESORIER"]:
            return ROLE_TRESORIER

        return utilisateur.role

    return None


def utilisateur_obligatoire(request):
    utilisateur = obtenir_utilisateur_metier(request)

    if not utilisateur:
        messages.error(
            request,
            "Votre compte ne possède pas de profil métier actif."
        )

    return utilisateur


def acces_interdit(request):
    messages.error(
        request,
        "Vous n'avez pas l'autorisation d'effectuer cette action."
    )
    return redirect("courriers:liste")


# ============================================================
# HISTORIQUE
# ============================================================

def enregistrer_historique(
    courrier,
    utilisateur,
    action,
    ancienne_valeur=None,
    nouvelle_valeur=None
):
    Historique.objects.create(
        courrier=courrier,
        utilisateur=utilisateur,
        action=action,
        ancienne_valeur=ancienne_valeur,
        nouvelle_valeur=nouvelle_valeur,
        date_action=timezone.now()
    )


# ============================================================
# NOTIFICATIONS
# ============================================================

def notifier(
    utilisateur,
    message,
    courrier=None,
    type_notification=None
):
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


def notifier_tresoriers(
    message,
    courrier=None,
    type_notification=None
):
    tresoriers = Utilisateur.objects.filter(
        role__in=["TG", "TRESORIER"],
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
# TRANSMISSIONS
# ============================================================

def transmettre_courrier(
    courrier,
    expediteur,
    destinataire,
    observation=""
):
    # 1. Créer la transmission
    transmission = Transmission.objects.create(
        courrier=courrier,
        expediteur=expediteur,
        destinataire=destinataire,
        date_transmission=timezone.now(),
        statut=TRANSMISSION_EN_ATTENTE,
        observation=observation
    )

    # 2. Enregistrer l'action dans l'historique
    enregistrer_historique(
        courrier=courrier,
        utilisateur=expediteur,
        action="TRANSMISSION DU COURRIER",
        ancienne_valeur=None,
        nouvelle_valeur=(
            f"Courrier transmis à "
            f"{destinataire.prenom or ''} {destinataire.nom}. "
            f"Statut : {TRANSMISSION_EN_ATTENTE}. "
            f"Observation : {observation or 'Aucune'}."
        )
    )

    # 3. Envoyer une notification au destinataire
    notifier(
        utilisateur=destinataire,
        courrier=courrier,
        message=(
            f"Le courrier {courrier.reference} vous a été transmis."
        ),
        type_notification="TRANSMISSION"
    )

    # 4. Retourner la transmission créée
    return transmission
# ============================================================
# ACCÈS AUX COURRIERS SELON LE RÔLE
# ============================================================

def obtenir_courriers_role(utilisateur, role):

    if role == ROLE_TRESORIER:
        return Courrier.objects.all()

    if role == ROLE_ACCUEIL:
        return Courrier.objects.filter(
            enregistre_par=utilisateur
        )

    if role == ROLE_AGENT:
        return Courrier.objects.filter(
            affectation__agent=utilisateur
        )

    return Courrier.objects.none()


def courrier_accessible(courrier, utilisateur, role):

    if role == ROLE_TRESORIER:
        return True

    if role == ROLE_ACCUEIL:
        return courrier.enregistre_par_id == utilisateur.id

    if role == ROLE_AGENT:
        return Affectation.objects.filter(
            courrier=courrier,
            agent=utilisateur
        ).exists()

    return False


# ============================================================
# PRÉPARATION DES DONNÉES POUR LE TABLEAU
# ============================================================

def preparer_courriers_affichage(courriers):

    for courrier in courriers:

        affectation = Affectation.objects.filter(
            courrier=courrier,
            date_fin__isnull=True
        ).select_related(
            "agent"
        ).first()

        courrier.affectation_active = affectation

        courrier.agent_actuel = (
            affectation.agent
            if affectation
            else None
        )

        # Dernière transmission destinée au Trésorier
        courrier.transmission_tg = Transmission.objects.filter(
            courrier=courrier,
            destinataire__role__in=["TG", "TRESORIER"]
        ).select_related(
            "destinataire"
        ).order_by(
            "-date_transmission"
        ).first()

        # Dernière transmission destinée à l'agent actuellement affecté
        courrier.transmission_agent = None

        if affectation:
            courrier.transmission_agent = Transmission.objects.filter(
                courrier=courrier,
                destinataire=affectation.agent
            ).order_by(
                "-date_transmission"
            ).first()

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
            and courrier.transmission_tg.statut == TRANSMISSION_RECU
        )

        courrier.recu_par_agent = (
            courrier.transmission_agent is not None
            and courrier.transmission_agent.statut == TRANSMISSION_RECU
        )

        courrier.demande_cloture = DemandeCloture.objects.filter(
            courrier=courrier
        ).first()

        courrier.archive = Archive.objects.filter(
            courrier=courrier
        ).first()

    return courriers


# ============================================================
# VUE PRINCIPALE : LISTE DES COURRIERS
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
        return HttpResponseForbidden("Accès non autorisé.")

    # ========================================================
    # TRAITEMENT DES ACTIONS POST
    # ========================================================

    if request.method == "POST":

        action = request.POST.get("action", "").strip()

        # ----------------------------------------------------
        # 1. CRÉER UN COURRIER : ACCUEIL
        # ----------------------------------------------------

        if action == "creer":

            if role != ROLE_ACCUEIL:
                return acces_interdit(request)

            try:
                reference = None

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
                    return redirect("courriers:liste")

                with transaction.atomic():

                    courrier = Courrier.objects.create(
                        reference=reference,
                        type=request.POST.get("type", "").strip(),
                        objet=request.POST.get("objet", "").strip(),
                        description=request.POST.get(
                            "description",
                            ""
                        ).strip(),
                        date_courrier=request.POST.get("date_courrier"),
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
                        courrier,
                        utilisateur,
                        "ENREGISTREMENT DU COURRIER",
                        None,
                        STATUT_ENREGISTRE
                    )

                    tresorier = Utilisateur.objects.filter(
                        role__in=["TG", "TRESORIER"],
                        actif=True
                    ).first()

                    if tresorier:
                        transmettre_courrier(
                            courrier,
                            utilisateur,
                            tresorier,
                            "Transmission initiale par l'accueil."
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

            return redirect("courriers:liste")
                      # ----------------------------------------------------
        # 2. SUPPRIMER UN COURRIER : TRESORIER UNIQUEMENT
        # ----------------------------------------------------

        elif action == "supprimer":

            # Vérification du rôle
            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier_id = request.POST.get("courrier_id", "").strip()

            if not courrier_id:
                messages.error(
                    request,
                    "Identifiant du courrier manquant."
                )
                return redirect("courriers:liste")

            try:
                with transaction.atomic():

                    courrier = get_object_or_404(
                        Courrier.objects.select_for_update(),
                        pk=courrier_id
                    )

                    reference = courrier.reference

                    courrier.delete()

                messages.success(
                    request,
                    f"Le courrier {reference} a été supprimé avec succès."
                )

            except ProtectedError:
                messages.error(
                    request,
                    "Impossible de supprimer ce courrier : "
                    "il est encore lié à des transmissions, historiques "
                    "ou autres données protégées."
                )

            except Exception as erreur:
                messages.error(
                    request,
                    f"Erreur lors de la suppression : {str(erreur)}"
                )

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 2. RÉCEPTION PAR LE TRÉSORIER
        # ----------------------------------------------------

        elif action == "recevoir_tg":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                pk=request.POST.get("courrier_id")
            )

            transmission = Transmission.objects.filter(
                courrier=courrier,
                destinataire=utilisateur,
                statut=TRANSMISSION_EN_ATTENTE
            ).order_by(
                "-date_transmission"
            ).first()

            if not transmission:
                messages.error(
                    request,
                    "Aucune transmission en attente ne vous est destinée."
                )
                return redirect("courriers:liste")

            transmission.statut = TRANSMISSION_RECU
            transmission.date_reception = timezone.now()
            transmission.save(
                update_fields=["statut", "date_reception"]
            )

            courrier.date_reception = timezone.now()
            courrier.save(update_fields=["date_reception"])

            enregistrer_historique(
                courrier,
                utilisateur,
                "RÉCEPTION PAR LE TRÉSORIER",
                courrier.statut,
                courrier.statut
            )

            messages.success(
                request,
                "La réception du courrier a été confirmée."
            )

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 3. AFFECTER OU RÉAFFECTER UN COURRIER
        # ----------------------------------------------------

        elif action == "affecter":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                pk=request.POST.get("courrier_id")
            )

            # Nom du champ réellement envoyé par liste.html
            agent_id = request.POST.get(
                "agent_affecte",
                request.POST.get("agent_id")
            )

            agent = get_object_or_404(
                Utilisateur,
                pk=agent_id,
                role=ROLE_AGENT,
                actif=True
            )

            observation = request.POST.get(
                "observation",
                ""
            ).strip()

            ancienne_valeur = courrier.statut

            with transaction.atomic():

                affectation = Affectation.objects.filter(
                    courrier=courrier
                ).first()

                # Si une affectation existe, on la met à jour.
                if affectation:
                    affectation.agent = agent
                    affectation.affecte_par = utilisateur
                    affectation.date_affectation = timezone.now()
                    affectation.date_fin = None
                    affectation.observation = observation
                    affectation.save()

                else:
                    Affectation.objects.create(
                        courrier=courrier,
                        agent=agent,
                        affecte_par=utilisateur,
                        date_affectation=timezone.now(),
                        date_fin=None,
                        observation=observation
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
                    courrier,
                    utilisateur,
                    agent,
                    observation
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
                f"Le courrier a été affecté à {agent.nom} {agent.prenom}."
            )

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 4. RÉCEPTION PAR L'AGENT
        # ----------------------------------------------------

        elif action == "recevoir_agent":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                pk=request.POST.get("courrier_id")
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
                return redirect("courriers:liste")

            transmission = Transmission.objects.filter(
                courrier=courrier,
                destinataire=utilisateur,
                statut=TRANSMISSION_EN_ATTENTE
            ).order_by(
                "-date_transmission"
            ).first()

            if not transmission:
                messages.error(
                    request,
                    "Aucune transmission en attente n'a été trouvée."
                )
                return redirect("courriers:liste")

            # La réception ne démarre PAS automatiquement le traitement.
            # Le bouton Traiter fera passer le courrier à EN_COURS.
            transmission.statut = TRANSMISSION_RECU
            transmission.date_reception = timezone.now()
            transmission.save(
                update_fields=["statut", "date_reception"]
            )

            enregistrer_historique(
                courrier,
                utilisateur,
                "RÉCEPTION PAR L'AGENT",
                courrier.statut,
                courrier.statut
            )

            notifier_tresoriers(
                message=(
                    f"L'agent {utilisateur.nom} {utilisateur.prenom} "
                    f"a réceptionné le courrier {courrier.reference}."
                ),
                courrier=courrier,
                type_notification="RECEPTION_AGENT"
            )

            messages.success(
                request,
                "La réception du courrier a été confirmée. Vous pouvez maintenant commencer le traitement."
            )

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 5. CHANGER LE STATUT : TRAITER / TERMINER
        # ----------------------------------------------------

        elif action == "changer_statut":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                pk=request.POST.get("courrier_id")
            )

            # Ton template utilise nouveau_statut
            nouveau_statut = request.POST.get(
                "nouveau_statut",
                request.POST.get("statut", "")
            ).strip()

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
                return redirect("courriers:liste")

            transitions_autorisees = {
                STATUT_AFFECTE: [STATUT_EN_COURS],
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
                return redirect("courriers:liste")

            # Pour démarrer le traitement, l'agent doit avoir réceptionné.
            if nouveau_statut == STATUT_EN_COURS:

                transmission_recue = Transmission.objects.filter(
                    courrier=courrier,
                    destinataire=utilisateur,
                    statut=TRANSMISSION_RECU
                ).exists()

                if not transmission_recue:
                    messages.error(
                        request,
                        "Vous devez réceptionner le courrier avant de le traiter."
                    )
                    return redirect("courriers:liste")

            ancienne_valeur = courrier.statut

            courrier.statut = nouveau_statut
            courrier.date_modification = timezone.now()
            courrier.save(
                update_fields=[
                    "statut",
                    "date_modification"
                ]
            )

            if nouveau_statut == STATUT_EN_COURS:
                action_historique = "DÉBUT DU TRAITEMENT"
            else:
                action_historique = "FIN DU TRAITEMENT"

            enregistrer_historique(
                courrier,
                utilisateur,
                action_historique,
                ancienne_valeur,
                nouveau_statut
            )

            if nouveau_statut == STATUT_TRAITE:
                notifier_tresoriers(
                    message=(
                        f"Le courrier {courrier.reference} "
                        f"a été terminé par {utilisateur.nom} {utilisateur.prenom}."
                    ),
                    courrier=courrier,
                    type_notification="COURRIER_TRAITE"
                )

            messages.success(
                request,
                "Le statut du courrier a été mis à jour."
            )

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 6. AJOUTER UNE OBSERVATION
        # ----------------------------------------------------

        elif action == "observation":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                pk=request.POST.get("courrier_id")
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
                return redirect("courriers:liste")

            observation = request.POST.get(
                "observation",
                ""
            ).strip()

            if not observation:
                messages.error(
                    request,
                    "Veuillez saisir une observation."
                )
                return redirect("courriers:liste")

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

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 7. DEMANDER LA CLÔTURE : AGENT
        # ----------------------------------------------------

        elif action == "demander_cloture":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                pk=request.POST.get("courrier_id")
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
                return redirect("courriers:liste")

            if courrier.statut != STATUT_TRAITE:
                messages.error(
                    request,
                    "Le courrier doit être terminé avant de demander sa clôture."
                )
                return redirect("courriers:liste")

            motif = request.POST.get("motif", "").strip()

            with transaction.atomic():

                demande = DemandeCloture.objects.filter(
                    courrier=courrier
                ).first()

                if demande:
                    demande.demandeur = utilisateur
                    demande.valideur = None
                    demande.decision = DECISION_EN_ATTENTE
                    demande.date_demande = timezone.now()
                    demande.date_decision = None
                    demande.motif = motif
                    demande.save()

                else:
                    DemandeCloture.objects.create(
                        courrier=courrier,
                        demandeur=utilisateur,
                        valideur=None,
                        decision=DECISION_EN_ATTENTE,
                        date_demande=timezone.now(),
                        date_decision=None,
                        motif=motif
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
                        f"{utilisateur.nom} {utilisateur.prenom} "
                        f"demande la clôture du courrier {courrier.reference}."
                    ),
                    courrier=courrier,
                    type_notification="DEMANDE_CLOTURE"
                )

            messages.success(
                request,
                "Votre demande de clôture a été envoyée au Trésorier."
            )

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 8. VALIDER LA CLÔTURE : TRÉSORIER
        # ----------------------------------------------------

        elif action == "valider_cloture":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                pk=request.POST.get("courrier_id")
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
                return redirect("courriers:liste")

            if courrier.statut != STATUT_EN_ATTENTE_CLOTURE:
                messages.error(
                    request,
                    "Ce courrier n'est pas en attente de clôture."
                )
                return redirect("courriers:liste")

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

                # La clôture est une étape distincte de l'archivage.
                courrier.statut = STATUT_CLOTURE
                courrier.date_modification = timezone.now()
                courrier.save(
                    update_fields=[
                        "statut",
                        "date_modification"
                    ]
                )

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

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 9. REFUSER LA CLÔTURE : TRÉSORIER
        # ----------------------------------------------------

        elif action == "refuser_cloture":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                pk=request.POST.get("courrier_id")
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
                return redirect("courriers:liste")

            # Ton template envoie name="motif"
            motif_refus = request.POST.get(
                "motif",
                request.POST.get("motif_refus", "")
            ).strip()

            if not motif_refus:
                messages.error(
                    request,
                    "Veuillez indiquer le motif du refus."
                )
                return redirect("courriers:liste")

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

                # L'agent peut corriger le dossier et redemander la clôture.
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

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 10. ARCHIVER UN COURRIER : TRÉSORIER
        # ----------------------------------------------------

        elif action == "archiver":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = get_object_or_404(
                Courrier,
                pk=request.POST.get("courrier_id")
            )

            if courrier.statut != STATUT_CLOTURE:
                messages.error(
                    request,
                    "Seul un courrier clôturé peut être archivé."
                )
                return redirect("courriers:liste")

            if Archive.objects.filter(courrier=courrier).exists():
                messages.error(
                    request,
                    "Ce courrier est déjà archivé."
                )
                return redirect("courriers:liste")

            emplacement = request.POST.get(
                "emplacement",
                ""
            ).strip()

            observation_archive = request.POST.get(
                "observation_archive",
                request.POST.get("observation", "")
            ).strip()

            reference_archive = request.POST.get(
                "reference_archive",
                ""
            ).strip()

            if not emplacement:
                messages.error(
                    request,
                    "Veuillez renseigner l'emplacement de l'archive."
                )
                return redirect("courriers:liste")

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

            return redirect("courriers:liste")

        else:
            messages.error(
                request,
                "Action non reconnue."
            )
            return redirect("courriers:liste")

    # ========================================================
    # AFFICHAGE GET
    # ========================================================

    courriers = obtenir_courriers_role(
        utilisateur,
        role
    ).select_related(
        "service",
        "enregistre_par"
    ).order_by(
        "-date_enregistrement"
    )

    # --------------------------------------------------------
    # RECHERCHE
    # --------------------------------------------------------

    recherche = request.GET.get(
        "recherche",
        ""
    ).strip()

    if recherche:
        courriers = courriers.filter(
            Q(reference__icontains=recherche)
            | Q(objet__icontains=recherche)
            | Q(type__icontains=recherche)
            | Q(expediteur_externe__icontains=recherche)
            | Q(destinataire_externe__icontains=recherche)
        )

    # --------------------------------------------------------
    # FILTRE TYPE
    # --------------------------------------------------------

    type_filtre = request.GET.get(
        "type",
        ""
    ).strip()

    if type_filtre:
        courriers = courriers.filter(
            type=type_filtre
        )

    # --------------------------------------------------------
    # FILTRE PRIORITÉ
    # --------------------------------------------------------

    priorite_filtre = request.GET.get(
        "priorite",
        ""
    ).strip()

    if priorite_filtre:
        courriers = courriers.filter(
            priorite=priorite_filtre
        )

    # --------------------------------------------------------
    # FILTRE STATUT
    # --------------------------------------------------------

    statut_filtre = request.GET.get(
        "statut",
        ""
    ).strip()

    if statut_filtre:
        courriers = courriers.filter(
            statut=statut_filtre
        )

    # Nombre de résultats après filtres et avant pagination
    total_resultats = courriers.count()

    # --------------------------------------------------------
    # STATISTIQUES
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

        "attente_cloture": base_statistiques.filter(
            statut=STATUT_EN_ATTENTE_CLOTURE
        ).count(),

        "clotures": base_statistiques.filter(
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

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    courriers_page = preparer_courriers_affichage(
        page_obj.object_list
    )

    # --------------------------------------------------------
    # AGENTS DISPONIBLES
    # --------------------------------------------------------

    agents = []

    if role == ROLE_TRESORIER:
        agents = Utilisateur.objects.filter(
            role=ROLE_AGENT,
            actif=True
        ).order_by(
            "nom",
            "prenom"
        )

    # --------------------------------------------------------
    # CONTEXTE DU TEMPLATE
    # --------------------------------------------------------

    context = {
        "courriers": courriers_page,
        "page_obj": page_obj,
        "paginator": paginator,

        "agents": agents,

        "utilisateur_metier": utilisateur,
        "user_role": role,

        "statistiques": statistiques,

        "recherche": recherche,
        "type_filtre": type_filtre,
        "priorite_filtre": priorite_filtre,
        "statut_filtre": statut_filtre,

        "total_resultats": total_resultats,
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
        pk=courrier_id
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
    ).order_by(
        "-date_affectation"
    )

    transmissions = Transmission.objects.filter(
        courrier=courrier
    ).select_related(
        "expediteur",
        "destinataire"
    ).order_by(
        "-date_transmission"
    )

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
    ).order_by(
        "-date_action"
    )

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

    if role == ROLE_ACCUEIL:
        return HttpResponseForbidden(
            "Vous n'avez pas accès aux demandes de clôture."
        )

    if role not in [ROLE_TRESORIER, ROLE_AGENT]:
        return HttpResponseForbidden("Accès non autorisé.")

    demandes = DemandeCloture.objects.select_related(
        "courrier",
        "demandeur",
        "valideur"
    ).order_by(
        "-date_demande"
    )

    if role == ROLE_AGENT:
        demandes = demandes.filter(
            demandeur=utilisateur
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

    total_demandes = demandes.count()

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
        "total_demandes": total_demandes,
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
        "core/modules/clotures.html",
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

    # Seul le Trésorier consulte les archives
    if role != ROLE_TRESORIER:
        return HttpResponseForbidden(
            "Seul le Trésorier peut consulter les archives."
        )

    # --------------------------------------------------------
    # RÉCUPÉRER LES ARCHIVES
    # --------------------------------------------------------

    base_archives = Archive.objects.select_related(
        "courrier",
        "courrier__service",
        "courrier__enregistre_par"
    ).order_by(
        "-date_archivage"
    )

    # Nombre total d'archives, sans tenir compte des filtres
    total_archives = base_archives.count()

    # Archives enregistrées pendant le mois actuel
    maintenant = timezone.localtime()

    archives_mois = base_archives.filter(
        date_archivage__year=maintenant.year,
        date_archivage__month=maintenant.month
    ).count()

    # --------------------------------------------------------
    # RECHERCHE
    # --------------------------------------------------------

    recherche = request.GET.get("q", "").strip()

    archives = base_archives

    if recherche:
        archives = archives.filter(
            Q(courrier__reference__icontains=recherche)
            | Q(courrier__objet__icontains=recherche)
            | Q(reference_archive__icontains=recherche)
            | Q(emplacement__icontains=recherche)
            | Q(observation__icontains=recherche)
        )

    # --------------------------------------------------------
    # FILTRE PAR DATE
    # --------------------------------------------------------

    date_debut = request.GET.get("date_debut", "").strip()
    date_fin = request.GET.get("date_fin", "").strip()

    date_debut_obj = parse_date(date_debut) if date_debut else None
    date_fin_obj = parse_date(date_fin) if date_fin else None

    if date_debut_obj:
        archives = archives.filter(
            date_archivage__gte=date_debut_obj
        )

    if date_fin_obj:
        archives = archives.filter(
            date_archivage__lte=date_fin_obj
        )

    # --------------------------------------------------------
    # NOMBRE DE RÉSULTATS APRÈS FILTRES
    # --------------------------------------------------------

    total_resultats = archives.count()

    # --------------------------------------------------------
    # PAGINATION
    # --------------------------------------------------------

    paginator = Paginator(archives, 10)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    # --------------------------------------------------------
    # CONTEXTE
    # --------------------------------------------------------

    context = {
        "archives": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,

        "total_archives": total_archives,
        "archives_mois": archives_mois,
        "total_resultats": total_resultats,

        "recherche": recherche,
        "date_debut": date_debut,
        "date_fin": date_fin,

        "user_role": role,
        "utilisateur_metier": utilisateur,
    }

    return render(
        request,
        "core/modules/archivages.html",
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
    ).order_by(
        "-date_transmission"
    )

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
        return HttpResponseForbidden("Accès non autorisé.")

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
        "core/modules/transmissions.html",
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

    # ========================================================
    # SUPPRESSION D'UN HISTORIQUE : TRÉSORIER UNIQUEMENT
    # ========================================================

    if request.method == "POST":

        if role != ROLE_TRESORIER:
            return acces_interdit(request)

        action = request.POST.get("action", "").strip()

        if action == "supprimer_historique":

            historique_id = request.POST.get("historique_id")

            if not historique_id:
                messages.error(
                    request,
                    "Aucun historique sélectionné."
                )
                return redirect("courriers:historiques")

            try:
                with transaction.atomic():

                    historique = get_object_or_404(
                        Historique.objects.select_for_update(),
                        pk=historique_id
                    )

                    historique.delete()

                messages.success(
                    request,
                    "L'historique a été supprimé avec succès."
                )

            except Exception as erreur:
                messages.error(
                    request,
                    f"Erreur lors de la suppression : {erreur}"
                )

            return redirect("courriers:historiques")

    # ========================================================
    # AFFICHAGE DES HISTORIQUES
    # ========================================================

    historiques = Historique.objects.select_related(
        "courrier",
        "utilisateur"
    ).order_by("-date_action")

    # Respect des permissions selon le rôle
    if role in [ROLE_AGENT, ROLE_ACCUEIL]:

        historiques = historiques.filter(
            utilisateur=utilisateur
        )

    elif role != ROLE_TRESORIER:

        return HttpResponseForbidden(
            "Accès non autorisé."
        )

    # Recherche
    recherche = request.GET.get("q", "").strip()

    if recherche:
        historiques = historiques.filter(
            Q(courrier__reference__icontains=recherche)
            | Q(courrier__objet__icontains=recherche)
            | Q(action__icontains=recherche)
            | Q(utilisateur__nom__icontains=recherche)
            | Q(utilisateur__prenom__icontains=recherche)
            | Q(ancienne_valeur__icontains=recherche)
            | Q(nouvelle_valeur__icontains=recherche)
        )

    # Filtre par action
    action_filtre = request.GET.get("action", "").strip()

    if action_filtre:
        historiques = historiques.filter(
            action=action_filtre
        )

    total_historiques = historiques.count()

    # Pagination
    paginator = Paginator(historiques, 15)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    actions = Historique.objects.values_list(
        "action",
        flat=True
    ).distinct().order_by("action")

    context = {
        "historiques": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "total_historiques": total_historiques,
        "recherche": recherche,
        "action_filtre": action_filtre,
        "actions": actions,
        "user_role": role,
        "utilisateur_metier": utilisateur,
    }

    return render(
        request,
        "core/modules/historique.html",
        context
    )