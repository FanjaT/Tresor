
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction, connection
from django.db.models import Q
from django.shortcuts import render, redirect
from django.utils import timezone
from django.utils.dateparse import parse_date

from accounts.models import UserProfile
from core.models import (
    Utilisateur,
    Courrier,
    Affectation,
    Transmission,
)


# ============================================================
# 1. IDENTIFICATION DE L'UTILISATEUR ET DE SON RÔLE
# ============================================================

def obtenir_utilisateur_metier(user):

    try:
        profil = user.profile
    except (UserProfile.DoesNotExist, AttributeError):
        return None, None

    correspondance_roles = {
        "TG": "TRESORIER",
        "TRESORIER": "TRESORIER",
        "ACCUEIL": "ACCUEIL",
        "AGENT": "AGENT",
    }

    role = correspondance_roles.get(profil.role)

    if not role:
        return None, None

    utilisateur_metier = Utilisateur.objects.filter(
        username=user.username,
        role=role,
        actif=True
    ).first()

    return utilisateur_metier, role


# ============================================================
# 2. VUE PRINCIPALE : GESTION DES COURRIERS
# ============================================================

@login_required
def liste_courriers(request):

    print("\n========== GESTION DES COURRIERS ==========", flush=True)
    print("UTILISATEUR :", request.user.username, flush=True)
    print("MÉTHODE :", request.method, flush=True)

    # --------------------------------------------------------
    # IDENTIFICATION
    # --------------------------------------------------------

    utilisateur_metier, user_role = obtenir_utilisateur_metier(
        request.user
    )

    print("RÔLE :", user_role, flush=True)
    print("UTILISATEUR MÉTIER :", utilisateur_metier, flush=True)

    if not utilisateur_metier:

        messages.error(
            request,
            "Votre compte n'est pas correctement associé à un utilisateur métier actif."
        )

        return render(
            request,
            "courriers/liste.html",
            {
                "courriers": [],
                "agents": [],
                "user_role": user_role,
                "recherche": "",
                "type_filtre": "",
                "priorite_filtre": "",
                "statut_filtre": "",
                "courriers_en_attente_reception": 0,
            }
        )

    # ========================================================
    # 3. TRAITEMENT DES FORMULAIRES POST
    # ========================================================

    if request.method == "POST":

        print("FORMULAIRE REÇU :", request.POST, flush=True)

        action = request.POST.get("action", "creer")

        print("ACTION :", action, flush=True)

        # ====================================================
        # A. CRÉATION PAR ACCUEIL ET TRANSMISSION AU TRESORIER
        # ====================================================

        if action == "creer":

            if user_role != "ACCUEIL":

                messages.error(
                    request,
                    "Seul le personnel d'accueil peut créer un courrier."
                )

                return redirect(request.path)

            objet = request.POST.get("objet", "").strip()

            type_courrier = request.POST.get("type", "").strip()

            priorite = request.POST.get(
                "priorite", "NORMALE"
            ).strip()

            expediteur_externe = request.POST.get(
                "expediteur_externe", ""
            ).strip()

            date_saisie = request.POST.get(
                "date_courrier", ""
            ).strip()

            date_courrier = parse_date(date_saisie)

            types_autorises = [
                "ENTRANT",
                "SORTANT",
                "INTERNE",
            ]

            priorites_autorisees = [
                "FAIBLE",
                "NORMALE",
                "URGENTE",
            ]

            if not objet:

                messages.error(
                    request,
                    "L'objet du courrier est obligatoire."
                )

                return redirect(request.path)

            if type_courrier not in types_autorises:

                messages.error(
                    request,
                    "Type de courrier invalide."
                )

                return redirect(request.path)

            if priorite not in priorites_autorisees:

                messages.error(
                    request,
                    "Priorité invalide."
                )

                return redirect(request.path)

            if not date_courrier:

                messages.error(
                    request,
                    "Date du courrier invalide."
                )

                return redirect(request.path)

            tresorier = Utilisateur.objects.filter(
                role="TRESORIER",
                actif=True
            ).order_by("id").first()

            if not tresorier:

                messages.error(
                    request,
                    "Aucun Trésorier Général actif n'est enregistré."
                )

                return redirect(request.path)

            try:

                with transaction.atomic():

                    maintenant = timezone.now()

                    # Génération de la référence
                    with connection.cursor() as cursor:

                        cursor.execute(
                            "SELECT generer_reference(%s)",
                            [date_courrier.year]
                        )

                        resultat = cursor.fetchone()

                        if not resultat or not resultat[0]:

                            raise ValueError(
                                "Impossible de générer la référence du courrier."
                            )

                        reference = resultat[0]

                    # Création du courrier
                    courrier = Courrier.objects.create(

                        reference=reference,

                        type=type_courrier,

                        objet=objet,

                        date_courrier=date_courrier,

                        date_enregistrement=maintenant,

                        priorite=priorite,

                        statut="ENREGISTRE",

                        expediteur_externe=expediteur_externe,

                        enregistre_par=utilisateur_metier,

                        date_modification=maintenant,
                    )

                    # Transmission automatique au Trésorier
                    Transmission.objects.create(

                        courrier=courrier,

                        expediteur=utilisateur_metier,

                        destinataire=tresorier,

                        date_transmission=maintenant,

                        statut="EN_ATTENTE",

                        observation=(
                            "Première transmission du courrier "
                            "par l'accueil au Trésorier Général."
                        )
                    )

                messages.success(
                    request,
                    f"Le courrier {reference} a été enregistré "
                    "et transmis au Trésorier Général."
                )

                print(
                    "COURRIER CRÉÉ :", reference,
                    flush=True
                )

                print(
                    "TRANSMISSION AU TRESORIER EFFECTUÉE",
                    flush=True
                )

            except Exception as erreur:

                print(
                    "ERREUR CRÉATION :",
                    str(erreur),
                    flush=True
                )

                messages.error(
                    request,
                    f"Erreur lors de l'enregistrement : {erreur}"
                )

            return redirect(request.path)

        # ====================================================
        # B. RÉCEPTION DU COURRIER PAR LE TRESORIER
        # ====================================================

        elif action == "recevoir":

            if user_role != "TRESORIER":

                messages.error(
                    request,
                    "Seul le Trésorier Général peut réceptionner un courrier."
                )

                return redirect(request.path)

            courrier_id = request.POST.get("courrier_id")

            try:

                with transaction.atomic():

                    transmission = Transmission.objects.select_for_update().filter(

                        courrier_id=courrier_id,

                        destinataire=utilisateur_metier,

                        statut="EN_ATTENTE"

                    ).select_related(
                        "courrier"
                    ).first()

                    if not transmission:

                        messages.error(
                            request,
                            "Aucune transmission en attente de réception pour ce courrier."
                        )

                        return redirect(request.path)

                    transmission.statut = "RECU"

                    transmission.save(
                        update_fields=["statut"]
                    )

                    reference = transmission.courrier.reference

                messages.success(
                    request,
                    f"Le courrier {reference} a été réceptionné avec succès."
                )

                print(
                    "COURRIER RÉCEPTIONNÉ PAR LE TRESORIER :",
                    reference,
                    flush=True
                )

            except Exception as erreur:

                print(
                    "ERREUR RÉCEPTION :",
                    str(erreur),
                    flush=True
                )

                messages.error(
                    request,
                    f"Erreur pendant la réception : {erreur}"
                )

            return redirect(request.path)

        # ====================================================
        # C. AFFECTATION DU COURRIER PAR LE TRESORIER
        # ====================================================

        elif action == "affecter":

            if user_role != "TRESORIER":

                messages.error(
                    request,
                    "Seul le Trésorier Général peut affecter un courrier."
                )

                return redirect(request.path)

            courrier_id = request.POST.get("courrier_id")

            agent_id = request.POST.get("agent_affecte")

            try:

                with transaction.atomic():

                    courrier = Courrier.objects.select_for_update().filter(
                        id=courrier_id
                    ).first()

                    if not courrier:

                        messages.error(
                            request,
                            "Le courrier demandé n'existe pas."
                        )

                        return redirect(request.path)

                    # Vérification de la réception
                    reception_autorisee = Transmission.objects.filter(

                        courrier=courrier,

                        destinataire=utilisateur_metier,

                        statut="RECU"

                    ).exists()

                    if not reception_autorisee:

                        messages.error(
                            request,
                            "Vous devez réceptionner ce courrier avant de l'affecter."
                        )

                        return redirect(request.path)

                    # Vérification de l'agent
                    agent = Utilisateur.objects.filter(

                        id=agent_id,

                        role="AGENT",

                        actif=True

                    ).first()

                    if not agent:

                        messages.error(
                            request,
                            "Agent invalide ou inactif."
                        )

                        return redirect(request.path)

                    # Vérification d'une affectation active
                    affectation_existante = Affectation.objects.filter(

                        courrier=courrier,

                        date_fin__isnull=True

                    ).first()

                    if affectation_existante:

                        messages.error(
                            request,
                            "Ce courrier possède déjà une affectation active."
                        )

                        return redirect(request.path)

                    maintenant = timezone.now()

                    Affectation.objects.create(

                        courrier=courrier,

                        agent=agent,

                        affecte_par=utilisateur_metier,

                        date_affectation=maintenant,
                    )

                    courrier.statut = "AFFECTE"

                    courrier.date_modification = maintenant

                    courrier.save(
                        update_fields=[
                            "statut",
                            "date_modification"
                        ]
                    )

                messages.success(
                    request,
                    f"Le courrier {courrier.reference} a été affecté à "
                    f"{agent.nom} {agent.prenom or ''}."
                )

                print(
                    "COURRIER AFFECTÉ :",
                    courrier.reference,
                    "AGENT :",
                    agent.username,
                    flush=True
                )

            except Exception as erreur:

                print(
                    "ERREUR AFFECTATION :",
                    str(erreur),
                    flush=True
                )

                messages.error(
                    request,
                    f"Erreur pendant l'affectation : {erreur}"
                )

            return redirect(request.path)

        else:

            messages.error(
                request,
                "Action non reconnue."
            )

            print(
                "ACTION INCONNUE :",
                action,
                flush=True
            )

            return redirect(request.path)

    # ========================================================
    # 4. RÉCUPÉRATION DES COURRIERS SELON LE RÔLE
    # ========================================================

    courriers = Courrier.objects.all()

    # ACCUEIL : ses courriers enregistrés
    if user_role == "ACCUEIL":

        courriers = courriers.filter(
            enregistre_par=utilisateur_metier
        )

    # TRESORIER : courriers qui lui ont été transmis
    elif user_role == "TRESORIER":

        ids_courriers = Transmission.objects.filter(

            destinataire=utilisateur_metier

        ).values_list(
            "courrier_id",
            flat=True
        )

        courriers = courriers.filter(
            id__in=ids_courriers
        )

    # AGENT : courriers qui lui sont affectés
    elif user_role == "AGENT":

        ids_courriers = Affectation.objects.filter(

            agent=utilisateur_metier,

            date_fin__isnull=True

        ).values_list(
            "courrier_id",
            flat=True
        )

        courriers = courriers.filter(
            id__in=ids_courriers
        )

    # ========================================================
    # 5. FILTRES
    # ========================================================

    recherche = request.GET.get(
        "recherche", ""
    ).strip()

    type_filtre = request.GET.get(
        "type", ""
    ).strip()

    priorite_filtre = request.GET.get(
        "priorite", ""
    ).strip()

    statut_filtre = request.GET.get(
        "statut", ""
    ).strip()

    if recherche:

        courriers = courriers.filter(

            Q(reference__icontains=recherche)
            | Q(objet__icontains=recherche)
            | Q(expediteur_externe__icontains=recherche)

        )

    if type_filtre in [
        "ENTRANT",
        "SORTANT",
        "INTERNE"
    ]:

        courriers = courriers.filter(
            type=type_filtre
        )

    if priorite_filtre in [
        "FAIBLE",
        "NORMALE",
        "URGENTE"
    ]:

        courriers = courriers.filter(
            priorite=priorite_filtre
        )

    if statut_filtre:

        courriers = courriers.filter(
            statut=statut_filtre
        )

    # ========================================================
    # 6. OPTIMISATION ET RÉCUPÉRATION DES COURRIERS
    # ========================================================

    courriers = courriers.select_related(
        "enregistre_par",
        "service"
    ).prefetch_related(
        "affectation__agent",
        "affectation__affecte_par"
    ).order_by(
        "-date_enregistrement"
    )

    # Conversion en liste
    courriers = list(courriers)

    # IMPORTANT :
    # Ne pas faire courrier.agent_actuel = ...
    # agent_actuel est une propriété du modèle Courrier.
    # Elle doit être consultée en lecture seule dans le template.

    # ========================================================
    # 7. ÉTAT DE TRANSMISSION AU TRESORIER
    # ========================================================

    ids = [
        courrier.id
        for courrier in courriers
    ]

    transmissions_tg = Transmission.objects.filter(

        courrier_id__in=ids,

        destinataire__role="TRESORIER"

    ).order_by(
        "-date_transmission"
    )

    transmissions_par_courrier = {}

    for transmission in transmissions_tg:

        if transmission.courrier_id not in transmissions_par_courrier:

            transmissions_par_courrier[
                transmission.courrier_id
            ] = transmission

    for courrier in courriers:

        transmission = transmissions_par_courrier.get(
            courrier.id
        )

        courrier.transmission_tg_statut = (
            transmission.statut if transmission else None
        )

        courrier.recu_par_tg = (
            transmission is not None
            and transmission.statut == "RECU"
        )

    # Nombre de courriers en attente de réception
    courriers_en_attente_reception = sum(

        1 for courrier in courriers

        if courrier.transmission_tg_statut == "EN_ATTENTE"

    ) if user_role == "TRESORIER" else 0

    # ========================================================
    # 8. AGENTS DISPONIBLES POUR LE TRESORIER
    # ========================================================

    agents = []

    if user_role == "TRESORIER":

        agents = Utilisateur.objects.filter(

            role="AGENT",

            actif=True

        ).order_by(
            "nom",
            "prenom"
        )

    # ========================================================
    # 9. CONTEXTE DE LA PAGE
    # ========================================================

    context = {

        "courriers": courriers,

        "agents": agents,

        "user_role": user_role,

        "recherche": recherche,

        "type_filtre": type_filtre,

        "priorite_filtre": priorite_filtre,

        "statut_filtre": statut_filtre,

        "courriers_en_attente_reception": courriers_en_attente_reception,

    }

    print(
        "NOMBRE DE COURRIERS AFFICHÉS :",
        len(courriers),
        flush=True
    )

    print(
        "COURRIERS EN ATTENTE DE RÉCEPTION :",
        courriers_en_attente_reception,
        flush=True
    )

    print(
        "========== FIN GESTION DES COURRIERS ==========\n",
        flush=True
    )

    return render(
        request,
        "courriers/liste.html",
        context
    )
