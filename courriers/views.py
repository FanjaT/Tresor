
import os
import unicodedata

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction, connection
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.http import HttpResponseForbidden, FileResponse, Http404
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.text import get_valid_filename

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

from .models import PieceJointe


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
# NORMALISATION DES RÔLES MÉTIER
# ============================================================

def normaliser_role(role):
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


CORRESPONDANCE_ROLES = {
    "TG": ROLE_TRESORIER,
    "TRESORIER": ROLE_TRESORIER,
    "TRESORIERGENERAL": ROLE_TRESORIER,
    "ACCUEIL": ROLE_ACCUEIL,
    "AGENT": ROLE_AGENT,
}


# ============================================================
# UTILISATEURS MÉTIER
# ============================================================

def obtenir_utilisateur_metier(request):
    if not request.user.is_authenticated:
        return None

    return Utilisateur.objects.filter(
        username=request.user.username,
        actif=True
    ).first()


def obtenir_role(request):
    utilisateur = obtenir_utilisateur_metier(request)

    if not utilisateur:
        return None

    role_normalise = normaliser_role(utilisateur.role)

    return CORRESPONDANCE_ROLES.get(role_normalise)

def obtenir_tresoriers_actifs():
    """
    Retourne tous les utilisateurs métier actifs ayant
    le rôle TG, TRESORIER ou TRESORIER GENERAL.
    """
    tresoriers = []

    utilisateurs = Utilisateur.objects.filter(
        actif=True
    ).order_by("id")

    for utilisateur in utilisateurs:
        role = normaliser_role(utilisateur.role)

        if role in (
            "TG",
            "TRESORIER",
            "TRESORIERGENERAL",
        ):
            tresoriers.append(utilisateur)

    return tresoriers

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


def role_autorise(role):
    return role in [
        ROLE_TRESORIER,
        ROLE_ACCUEIL,
        ROLE_AGENT
    ]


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
    return Historique.objects.create(
        courrier=courrier,
        utilisateur=utilisateur,
        action=action,
        ancienne_valeur=ancienne_valeur,
        nouvelle_valeur=nouvelle_valeur,
        date_action=timezone.now()
    )


# ============================================================
# NOTIFICATIONS MÉTIER
# ============================================================

def notifier(
    utilisateur,
    message,
    courrier=None,
    type_notification=None
):
    """
    Crée une notification pour un utilisateur métier.
    """

    if not utilisateur:
        return None

    return Notification.objects.create(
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
    type_notification="TRANSMISSION"
):
    """
    Envoie une notification à tous les Trésoriers Généraux actifs.
    """
    notifications_creees = []

    for tresorier in obtenir_tresoriers_actifs():
        notification = notifier(
            utilisateur=tresorier,
            message=message,
            type_notification=type_notification,
            courrier=courrier
        )

        if notification:
            notifications_creees.append(notification)

    return notifications_creees
# ============================================================
# TRANSMISSIONS
# ============================================================

def transmettre_courrier(
    courrier,
    expediteur,
    destinataire,
    observation=""
):
    """
    Crée une transmission et une notification individuelles.

    Protection contre les doublons :
    - Si une transmission est déjà en attente pour ce destinataire,
      elle n'est pas recréée.
    - Si une ancienne transmission est déjà reçue, une nouvelle
      transmission peut être créée. Cela permet les réaffectations.
    """

    if not courrier or not expediteur or not destinataire:
        raise ValueError(
            "Le courrier, l'expéditeur et le destinataire sont obligatoires."
        )

    with transaction.atomic():

        # Verrouillage du courrier pour éviter deux créations
        # simultanées de transmissions identiques.
        Courrier.objects.select_for_update().get(
            pk=courrier.pk
        )

        transmission_existante = Transmission.objects.filter(
            courrier=courrier,
            destinataire=destinataire,
            statut=TRANSMISSION_EN_ATTENTE
        ).order_by(
            "-date_transmission"
        ).first()

        if transmission_existante:
            return transmission_existante

        transmission = Transmission.objects.create(
            courrier=courrier,
            expediteur=expediteur,
            destinataire=destinataire,
            date_transmission=timezone.now(),
            statut=TRANSMISSION_EN_ATTENTE,
            observation=observation
        )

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
            affectation__agent=utilisateur,
            affectation__date_fin__isnull=True
        )

    return Courrier.objects.none()


def courrier_accessible(courrier, utilisateur, role):

    if not utilisateur or not role:
        return False

    if role == ROLE_TRESORIER:
        return True

    if role == ROLE_ACCUEIL:
        return courrier.enregistre_par_id == utilisateur.id

    if role == ROLE_AGENT:
        return Affectation.objects.filter(
            courrier=courrier,
            agent=utilisateur,
            date_fin__isnull=True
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
            affectation.agent if affectation else None
        )

        transmissions = Transmission.objects.filter(
            courrier=courrier
        ).select_related(
            "destinataire"
        ).order_by(
            "-date_transmission"
        )

        courrier.transmission_tg = next(
            (
                transmission
                for transmission in transmissions
                if CORRESPONDANCE_ROLES.get(
                    normaliser_role(transmission.destinataire.role)
                ) == ROLE_TRESORIER
            ),
            None
        )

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
            if courrier.transmission_tg else None
        )

        courrier.transmission_agent_statut = (
            courrier.transmission_agent.statut
            if courrier.transmission_agent else None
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

        courrier.nombre_pieces_jointes = PieceJointe.objects.filter(
            courrier=courrier
        ).count()

    return courriers


# ============================================================
# GESTION DES PIÈCES JOINTES
# ============================================================

EXTENSIONS_AUTORISEES = {
    ".pdf": ("application/pdf", b"%PDF-"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
}

TAILLE_MAX_FICHIER = 15 * 1024 * 1024
NOMBRE_MAX_FICHIERS = 10


def valider_pieces_jointes(fichiers):

    if len(fichiers) > NOMBRE_MAX_FICHIERS:
        raise ValueError(
            "Vous pouvez joindre au maximum 10 documents."
        )

    fichiers_valides = []

    for fichier in fichiers:

        nom = os.path.basename(
            fichier.name.replace("\\", "/")
        )

        extension = os.path.splitext(nom)[1].lower()

        if extension not in EXTENSIONS_AUTORISEES:
            raise ValueError(
                f"Format non autorisé : {nom}"
            )

        if fichier.size == 0:
            raise ValueError(
                f"Le fichier {nom} est vide."
            )

        if fichier.size > TAILLE_MAX_FICHIER:
            raise ValueError(
                f"Le fichier {nom} dépasse la limite de 15 Mo."
            )

        mime, signature = EXTENSIONS_AUTORISEES[extension]

        fichier.seek(0)
        entete = fichier.read(len(signature))
        fichier.seek(0)

        if entete != signature:
            raise ValueError(
                f"Le contenu du fichier {nom} ne correspond pas à son format."
            )

        nom_propre = get_valid_filename(nom)[:255]

        fichiers_valides.append({
            "fichier": fichier,
            "nom": nom_propre,
            "mime": mime,
            "taille": fichier.size,
        })

    return fichiers_valides


def enregistrer_pieces_jointes(
    courrier,
    utilisateur,
    fichiers_valides
):

    for element in fichiers_valides:

        PieceJointe.objects.create(
            courrier=courrier,
            fichier=element["fichier"],
            nom_original=element["nom"],
            type_mime=element["mime"],
            taille=element["taille"],
            ajoute_par=utilisateur,
            date_ajout=timezone.now()
        )


# ============================================================
# OUTIL : RÉCUPÉRER UN COURRIER DEPUIS UN POST
# ============================================================

def obtenir_courrier_post(request):

    courrier_id = request.POST.get(
        "courrier_id",
        ""
    ).strip()

    if not courrier_id:
        messages.error(
            request,
            "Identifiant du courrier manquant."
        )
        return None

    return get_object_or_404(
        Courrier,
        pk=courrier_id
    )


# ============================================================
# VUE PRINCIPALE : LISTE DES COURRIERS
# ============================================================

@login_required
def liste_courriers(request):

    utilisateur = utilisateur_obligatoire(request)

    if not utilisateur:
        return redirect("login")

    role = obtenir_role(request)

    if not role_autorise(role):
        return HttpResponseForbidden(
            "Accès non autorisé."
        )

    # ========================================================
    # TRAITEMENT DES ACTIONS POST
    # ========================================================

    if request.method == "POST":

        action = request.POST.get(
            "action",
            ""
        ).strip()

        # ----------------------------------------------------
        # 1. CRÉER UN COURRIER : ACCUEIL
        # ----------------------------------------------------

        if action == "creer":

            if role != ROLE_ACCUEIL:
                return acces_interdit(request)

            try:
                fichiers_valides = valider_pieces_jointes(
                    request.FILES.getlist("pieces_jointes")
                )

                type_courrier = request.POST.get(
                    "type",
                    ""
                ).strip()

                objet = request.POST.get(
                    "objet",
                    ""
                ).strip()

                date_courrier = parse_date(
                    request.POST.get(
                        "date_courrier",
                        ""
                    )
                )

                priorite = request.POST.get(
                    "priorite",
                    "NORMALE"
                ).strip()

                expediteur = request.POST.get(
                    "expediteur_externe",
                    ""
                ).strip()

                destinataire = request.POST.get(
                    "destinataire_externe",
                    ""
                ).strip()

                mode_expedition = request.POST.get(
                    "mode_expedition",
                    ""
                ).strip()

                description = request.POST.get(
                    "description",
                    ""
                ).strip()

                if type_courrier not in [
                    "ENTRANT",
                    "SORTANT",
                    "INTERNE"
                ]:
                    raise ValueError(
                        "Veuillez sélectionner un type de courrier valide."
                    )

                if not objet:
                    raise ValueError(
                        "L'objet du courrier est obligatoire."
                    )

                if not date_courrier:
                    raise ValueError(
                        "Veuillez renseigner une date de courrier valide."
                    )

                if priorite not in [
                    "FAIBLE",
                    "NORMALE",
                    "URGENTE"
                ]:
                    raise ValueError(
                        "Priorité invalide."
                    )

                if type_courrier == "SORTANT":

                    if not destinataire:
                        raise ValueError(
                            "Le destinataire est obligatoire pour un courrier sortant."
                        )

                    if not mode_expedition:
                        raise ValueError(
                            "Le mode d'expédition est obligatoire pour un courrier sortant."
                        )

                with transaction.atomic():

                    # Génération automatique de la référence.
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT generer_reference(%s)",
                            [timezone.localdate().year]
                        )

                        resultat = cursor.fetchone()

                    reference = resultat[0] if resultat else None

                    if not reference:
                        raise ValueError(
                            "Impossible de générer la référence du courrier."
                        )

                    # Création du courrier.
                    courrier = Courrier.objects.create(
                        reference=reference,
                        type=type_courrier,
                        objet=objet,
                        description=description,
                        date_courrier=date_courrier,
                        date_enregistrement=timezone.now(),
                        priorite=priorite,
                        statut=STATUT_ENREGISTRE,
                        expediteur_externe=expediteur,
                        destinataire_externe=destinataire,
                        mode_expedition=mode_expedition,
                        service=utilisateur.service,
                        enregistre_par=utilisateur,
                        date_modification=timezone.now()
                    )

                    # Enregistrement des pièces jointes.
                    enregistrer_pieces_jointes(
                        courrier,
                        utilisateur,
                        fichiers_valides
                    )

                    # Historique.
                    enregistrer_historique(
                        courrier,
                        utilisateur,
                        "ENREGISTREMENT DU COURRIER",
                        None,
                        STATUT_ENREGISTRE
                    )

                    # Récupération de TOUS les Trésoriers actifs.
                    tresoriers = obtenir_tresoriers_actifs()

                    if not tresoriers:
                        raise ValueError(
                            "Aucun utilisateur métier ayant le rôle "
                            "Trésorier Général n'est actif."
                        )
                # ==========================================
                # NOTIFICATION DE TOUS LES TRESORIERS ACTIFS
                # ==========================================

                tresoriers = obtenir_tresoriers_actifs()

                if not tresoriers:
                    raise ValueError(
                        "Aucun Trésorier Général actif n'a été trouvé."
                    )

                message_notification = (
                    f"Nouveau courrier enregistré : {courrier.reference}. "
                    f"Objet : {courrier.objet}. "
                    "Ce courrier attend votre prise en charge."
                )

                notifications_creees = notifier_tresoriers(
                    message=message_notification,
                    courrier=courrier,
                    type_notification="TRANSMISSION"
                )

                if not notifications_creees:
                    raise ValueError(
                        "Les notifications destinées aux Trésoriers "
                        "n'ont pas pu être créées."
                    )

                messages.success(
                    request,
                    f"Le courrier {reference} a été enregistré avec succès "
                    f"et les Trésoriers actifs ont été notifiés."
                )

            except ValueError as erreur:
                messages.error(
                    request,
                    str(erreur)
                )

            except Exception as erreur:
                messages.error(
                    request,
                    "Une erreur est survenue lors de l'enregistrement "
                    "du courrier. Vérifiez les données et la configuration "
                    "de la base de données."
                )

            return redirect("courriers:liste")
        # ----------------------------------------------------
        # 2. SUPPRIMER UN COURRIER : TRÉSORIER
        # ----------------------------------------------------

        elif action == "supprimer":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier_id = request.POST.get(
                "courrier_id",
                ""
            ).strip()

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
                    f"Le courrier {reference} a été supprimé."
                )

            except ProtectedError:
                messages.error(
                    request,
                    "Impossible de supprimer ce courrier : "
                    "il est lié à des transmissions, historiques ou "
                    "autres données protégées."
                )

            except Exception:
                messages.error(
                    request,
                    "Une erreur est survenue pendant la suppression du courrier."
                )

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 3. RÉCEPTION PAR LE TRÉSORIER
        # ----------------------------------------------------

        elif action == "recevoir_tg":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = obtenir_courrier_post(request)

            if not courrier:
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
                    "Aucune transmission en attente ne vous est destinée."
                )
                return redirect("courriers:liste")

            with transaction.atomic():

                transmission = Transmission.objects.select_for_update().get(
                    pk=transmission.pk
                )

                transmission.statut = TRANSMISSION_RECU
                transmission.date_reception = timezone.now()

                transmission.save(
                    update_fields=[
                        "statut",
                        "date_reception"
                    ]
                )

                courrier.date_reception = timezone.localdate()

                courrier.save(
                    update_fields=["date_reception"]
                )

                enregistrer_historique(
                    courrier,
                    utilisateur,
                    "RÉCEPTION PAR LE TRÉSORIER",
                    STATUT_ENREGISTRE,
                    "REÇU PAR LE TRÉSORIER"
                )

            messages.success(
                request,
                "La réception du courrier a été confirmée."
            )

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 4. AFFECTER OU RÉAFFECTER UN COURRIER
        # ----------------------------------------------------

        elif action == "affecter":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = obtenir_courrier_post(request)

            if not courrier:
                return redirect("courriers:liste")

            if courrier.statut in [
                STATUT_CLOTURE,
                STATUT_ARCHIVE
            ]:
                messages.error(
                    request,
                    "Un courrier clôturé ou archivé ne peut pas être affecté."
                )
                return redirect("courriers:liste")

            agent_id = request.POST.get(
                "agent_affecte",
                request.POST.get("agent_id", "")
            )

            if not agent_id:
                messages.error(
                    request,
                    "Veuillez sélectionner un agent."
                )
                return redirect("courriers:liste")

            agent = get_object_or_404(
                Utilisateur,
                pk=agent_id,
                actif=True
            )

            if CORRESPONDANCE_ROLES.get(
                normaliser_role(agent.role)
            ) != ROLE_AGENT:
                messages.error(
                    request,
                    "L'utilisateur sélectionné n'est pas un agent actif."
                )
                return redirect("courriers:liste")

            observation = request.POST.get(
                "observation",
                ""
            ).strip()

            with transaction.atomic():

                courrier = Courrier.objects.select_for_update().get(
                    pk=courrier.pk
                )

                ancienne_valeur = courrier.statut

                affectation = Affectation.objects.filter(
                    courrier=courrier
                ).first()

                if affectation:

                    # Si l'agent change, l'ancienne affectation est terminée.
                    if affectation.agent_id != agent.id:
                        affectation.date_fin = timezone.now()
                        affectation.save(
                            update_fields=["date_fin"]
                        )

                        Affectation.objects.create(
                            courrier=courrier,
                            agent=agent,
                            affecte_par=utilisateur,
                            date_affectation=timezone.now(),
                            date_fin=None,
                            observation=observation
                        )

                    else:
                        # Réactivation de l'affectation existante.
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
                courrier.service = agent.service
                courrier.date_modification = timezone.now()

                courrier.save(
                    update_fields=[
                        "statut",
                        "service",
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
        # 5. RÉCEPTION PAR L'AGENT
        # ----------------------------------------------------

        elif action == "recevoir_agent":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = obtenir_courrier_post(request)

            if not courrier:
                return redirect("courriers:liste")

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

            with transaction.atomic():

                transmission = Transmission.objects.select_for_update().get(
                    pk=transmission.pk
                )

                transmission.statut = TRANSMISSION_RECU
                transmission.date_reception = timezone.now()

                transmission.save(
                    update_fields=[
                        "statut",
                        "date_reception"
                    ]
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
                "La réception du courrier a été confirmée. "
                "Vous pouvez maintenant commencer le traitement."
            )

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 6. CHANGER LE STATUT : TRAITER / TERMINER
        # ----------------------------------------------------

        elif action == "changer_statut":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = obtenir_courrier_post(request)

            if not courrier:
                return redirect("courriers:liste")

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

            with transaction.atomic():

                courrier = Courrier.objects.select_for_update().get(
                    pk=courrier.pk
                )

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
                            f"a été terminé par {utilisateur.nom} "
                            f"{utilisateur.prenom}."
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
        # 7. AJOUTER UNE OBSERVATION
        # ----------------------------------------------------

        elif action == "observation":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = obtenir_courrier_post(request)

            if not courrier:
                return redirect("courriers:liste")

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

            affectation.save(
                update_fields=["observation"]
            )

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
        # 8. DEMANDER LA CLÔTURE : AGENT
        # ----------------------------------------------------

        elif action == "demander_cloture":

            if role != ROLE_AGENT:
                return acces_interdit(request)

            courrier = obtenir_courrier_post(request)

            if not courrier:
                return redirect("courriers:liste")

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

            motif = request.POST.get(
                "motif",
                ""
            ).strip()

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
        # 9. VALIDER LA CLÔTURE : TRÉSORIER
        # ----------------------------------------------------

        elif action == "valider_cloture":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = obtenir_courrier_post(request)

            if not courrier:
                return redirect("courriers:liste")

            with transaction.atomic():

                demande = get_object_or_404(
                    DemandeCloture.objects.select_for_update(),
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
                    affectation.save(
                        update_fields=["date_fin"]
                    )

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
                "La clôture a été validée. "
                "Le courrier peut maintenant être archivé."
            )

            return redirect("courriers:liste")

        # ----------------------------------------------------
        # 10. REFUSER LA CLÔTURE : TRÉSORIER
        # ----------------------------------------------------

        elif action == "refuser_cloture":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = obtenir_courrier_post(request)

            if not courrier:
                return redirect("courriers:liste")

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

                demande = get_object_or_404(
                    DemandeCloture.objects.select_for_update(),
                    courrier=courrier
                )

                if demande.decision != DECISION_EN_ATTENTE:
                    messages.error(
                        request,
                        "Cette demande a déjà été traitée."
                    )
                    return redirect("courriers:liste")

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
        # 11. ARCHIVER UN COURRIER : TRÉSORIER
        # ----------------------------------------------------

        elif action == "archiver":

            if role != ROLE_TRESORIER:
                return acces_interdit(request)

            courrier = obtenir_courrier_post(request)

            if not courrier:
                return redirect("courriers:liste")

            if courrier.statut != STATUT_CLOTURE:
                messages.error(
                    request,
                    "Seul un courrier clôturé peut être archivé."
                )
                return redirect("courriers:liste")

            if Archive.objects.filter(
                courrier=courrier
            ).exists():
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
                    date_archivage=timezone.localdate(),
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

    type_filtre = request.GET.get(
        "type",
        ""
    ).strip()

    if type_filtre:
        courriers = courriers.filter(
            type=type_filtre
        )

    priorite_filtre = request.GET.get(
        "priorite",
        ""
    ).strip()

    if priorite_filtre:
        courriers = courriers.filter(
            priorite=priorite_filtre
        )

    statut_filtre = request.GET.get(
        "statut",
        ""
    ).strip()

    if statut_filtre:
        courriers = courriers.filter(
            statut=statut_filtre
        )

    total_resultats = courriers.count()

    # Statistiques.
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

    statistiques["cloture_archive"] = (
        statistiques["clotures"] + statistiques["archive"]
    )

    # Pagination.
    paginator = Paginator(courriers, 10)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    courriers_page = preparer_courriers_affichage(
        page_obj.object_list
    )

    # Agents disponibles.
    agents = []

    if role == ROLE_TRESORIER:
        agents = [
            agent
            for agent in Utilisateur.objects.filter(
                actif=True
            ).order_by("nom", "prenom")
            if CORRESPONDANCE_ROLES.get(
                normaliser_role(agent.role)
            ) == ROLE_AGENT
        ]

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

    if not role_autorise(role):
        return HttpResponseForbidden("Accès non autorisé.")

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

    pieces_jointes = PieceJointe.objects.filter(
        courrier=courrier
    ).select_related(
        "ajoute_par"
    ).order_by(
        "-date_ajout"
    )

    context = {
        "courrier": courrier,
        "affectations": affectations,
        "transmissions": transmissions,
        "demande_cloture": demande_cloture,
        "archive": archive,
        "historiques": historiques,
        "pieces_jointes": pieces_jointes,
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

    recherche = request.GET.get(
        "q",
        ""
    ).strip()

    decision = request.GET.get(
        "decision",
        ""
    ).strip()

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

    demandes_en_attente = demandes.filter(
        decision=DECISION_EN_ATTENTE
    ).count()

    demandes_validees = demandes.filter(
        decision=DECISION_VALIDEE
    ).count()

    demandes_refusees = demandes.filter(
        decision=DECISION_REFUSEE
    ).count()

    paginator = Paginator(demandes, 10)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    context = {
        "demandes": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "user_role": role,
        "utilisateur_metier": utilisateur,
        "recherche": recherche,
        "filtre_decision": decision,
        "total_demandes": total_demandes,
        "demandes_en_attente": demandes_en_attente,
        "demandes_validees": demandes_validees,
        "demandes_refusees": demandes_refusees,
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

    if role != ROLE_TRESORIER:
        return HttpResponseForbidden(
            "Seul le Trésorier peut consulter les archives."
        )

    base_archives = Archive.objects.select_related(
        "courrier",
        "courrier__service",
        "courrier__enregistre_par"
    ).order_by(
        "-date_archivage"
    )

    total_archives = base_archives.count()

    maintenant = timezone.localtime()

    archives_mois = base_archives.filter(
        date_archivage__year=maintenant.year,
        date_archivage__month=maintenant.month
    ).count()

    archives = base_archives

    recherche = request.GET.get(
        "q",
        ""
    ).strip()

    if recherche:
        archives = archives.filter(
            Q(courrier__reference__icontains=recherche)
            | Q(courrier__objet__icontains=recherche)
            | Q(reference_archive__icontains=recherche)
            | Q(emplacement__icontains=recherche)
            | Q(observation__icontains=recherche)
        )

    date_debut = request.GET.get(
        "date_debut",
        ""
    ).strip()

    date_fin = request.GET.get(
        "date_fin",
        ""
    ).strip()

    date_debut_obj = (
        parse_date(date_debut) if date_debut else None
    )

    date_fin_obj = (
        parse_date(date_fin) if date_fin else None
    )

    if date_debut and not date_debut_obj:
        messages.warning(
            request,
            "La date de début est invalide."
        )

    if date_fin and not date_fin_obj:
        messages.warning(
            request,
            "La date de fin est invalide."
        )

    if date_debut_obj:
        archives = archives.filter(
            date_archivage__gte=date_debut_obj
        )

    if date_fin_obj:
        archives = archives.filter(
            date_archivage__lte=date_fin_obj
        )

    total_resultats = archives.count()

    paginator = Paginator(archives, 10)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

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

    if not role_autorise(role):
        return HttpResponseForbidden("Accès non autorisé.")

    transmissions = Transmission.objects.select_related(
        "courrier",
        "expediteur",
        "destinataire"
    ).order_by(
        "-date_transmission"
    )

    if role in [ROLE_AGENT, ROLE_ACCUEIL]:

        transmissions = transmissions.filter(
            Q(expediteur=utilisateur)
            | Q(destinataire=utilisateur)
        )

    recherche = request.GET.get(
        "q",
        ""
    ).strip()

    if recherche:
        transmissions = transmissions.filter(
            Q(courrier__reference__icontains=recherche)
            | Q(courrier__objet__icontains=recherche)
            | Q(expediteur__nom__icontains=recherche)
            | Q(expediteur__prenom__icontains=recherche)
            | Q(destinataire__nom__icontains=recherche)
            | Q(destinataire__prenom__icontains=recherche)
        )

    total_transmissions = transmissions.count()

    paginator = Paginator(transmissions, 10)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    context = {
        "transmissions": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "total_transmissions": total_transmissions,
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

    if not role_autorise(role):
        return HttpResponseForbidden("Accès non autorisé.")

    if request.method == "POST":

        if role != ROLE_TRESORIER:
            return acces_interdit(request)

        action = request.POST.get(
            "action",
            ""
        ).strip()

        if action == "supprimer_historique":

            historique_id = request.POST.get(
                "historique_id",
                ""
            ).strip()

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

            except Exception:
                messages.error(
                    request,
                    "Une erreur est survenue lors de la suppression de l'historique."
                )

            return redirect("courriers:historiques")

        messages.error(
            request,
            "Action non reconnue."
        )

        return redirect("courriers:historiques")

    historiques = Historique.objects.select_related(
        "courrier",
        "utilisateur"
    ).order_by(
        "-date_action"
    )

    if role in [ROLE_AGENT, ROLE_ACCUEIL]:

        historiques = historiques.filter(
            utilisateur=utilisateur
        )

    recherche = request.GET.get(
        "q",
        ""
    ).strip()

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

    action_filtre = request.GET.get(
        "action",
        ""
    ).strip()

    if action_filtre:
        historiques = historiques.filter(
            action=action_filtre
        )

    total_historiques = historiques.count()

    paginator = Paginator(historiques, 15)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    actions = Historique.objects.all()

    if role in [ROLE_AGENT, ROLE_ACCUEIL]:
        actions = actions.filter(
            utilisateur=utilisateur
        )

    actions = actions.values_list(
        "action",
        flat=True
    ).distinct().order_by(
        "action"
    )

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


# ============================================================
# LISTE DES PIÈCES JOINTES D'UN COURRIER
# ============================================================

@login_required
def liste_pieces_jointes(request, courrier_id):

    utilisateur = utilisateur_obligatoire(request)

    if not utilisateur:
        return redirect("login")

    role = obtenir_role(request)

    if not role_autorise(role):
        return HttpResponseForbidden("Accès non autorisé.")

    courrier = get_object_or_404(
        Courrier,
        pk=courrier_id
    )

    if not courrier_accessible(
        courrier,
        utilisateur,
        role
    ):
        return HttpResponseForbidden(
            "Vous ne pouvez pas consulter les documents de ce courrier."
        )

    pieces = PieceJointe.objects.filter(
        courrier=courrier
    ).select_related(
        "ajoute_par"
    ).order_by(
        "-date_ajout"
    )

    context = {
        "courrier": courrier,
        "pieces": pieces,
        "user_role": role,
        "utilisateur_metier": utilisateur,
    }

    return render(
        request,
        "courriers/pieces_jointes.html",
        context
    )


# ============================================================
# OUVRIR / TÉLÉCHARGER UNE PIÈCE JOINTE
# ============================================================

@login_required
def ouvrir_piece_jointe(request, piece_id):

    utilisateur = utilisateur_obligatoire(request)

    if not utilisateur:
        return redirect("login")

    role = obtenir_role(request)

    if not role_autorise(role):
        return HttpResponseForbidden("Accès non autorisé.")

    piece = get_object_or_404(
        PieceJointe.objects.select_related("courrier"),
        pk=piece_id
    )

    if not courrier_accessible(
        piece.courrier,
        utilisateur,
        role
    ):
        return HttpResponseForbidden(
            "Accès interdit à cette pièce jointe."
        )

    try:
        fichier = piece.fichier.open("rb")

    except (FileNotFoundError, OSError, ValueError):
        raise Http404(
            "Le document demandé est introuvable."
        )

    telecharger = request.GET.get("download") == "1"

    response = FileResponse(
        fichier,
        as_attachment=telecharger,
        filename=piece.nom_original,
        content_type=piece.type_mime
    )

    response["X-Content-Type-Options"] = "nosniff"

    return response
