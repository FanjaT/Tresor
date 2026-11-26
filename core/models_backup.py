
from django.shortcuts import render, redirect
from django.http import Http404, HttpResponseForbidden
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q, Count
from django.utils import timezone
from django.db import models


def obtenir_role(request):
    """Récupérer le rôle depuis le profil Django."""
    try:
        return request.user.profile.role.upper()
    except (AttributeError, Exception):
        return None


def obtenir_utilisateur_metier(request):
    """
    Faire correspondre le compte Django à core.Utilisateur
    grâce au username.
    """
    return Utilisateur.objects.filter(
        username=request.user.username,
        actif=True
    ).select_related("service").first()


@login_required
def module_view(request, module):

    information = MODULES.get(module)

    if information is None:
        raise Http404("Module introuvable.")

    # Les autres modules conservent leur fonctionnement actuel.
    if module != "affectations":
        context = {
            "module": module,
            "information": information,
        }
        return render(request, information["template"], context)

    # ==========================================
    # 1. IDENTIFICATION
    # ==========================================

    role = obtenir_role(request)

    if role not in ["TG", "TRESORIER", "ACCUEIL", "AGENT"]:
        return HttpResponseForbidden("Rôle non autorisé.")

    utilisateur = obtenir_utilisateur_metier(request)

    if utilisateur is None:
        messages.error(
            request,
            "Votre compte ne possède pas de profil utilisateur métier "
            "actif dans OPTresor."
        )

        return render(
            request,
            information["template"],
            {
                "module": module,
                "information": information,
                "affectations": [],
                "peut_affecter": False,
                "utilisateur_metier": None,
                "courriers_disponibles": [],
                "agents": [],
                "total_affectations": 0,
                "affectations_jour": 0,
                "affectations_en_attente": 0,
            }
        )

    # ==========================================
    # 2. DÉTERMINER LES DROITS
    # ==========================================

    est_tresorier = role in ["TG", "TRESORIER"]
    est_agent = role == "AGENT"

    peut_affecter = est_tresorier

    # ==========================================
    # 3. LISTE DES AFFECTATIONS
    # ==========================================

    affectations = Affectation.objects.select_related(
        "courrier",
        "agent",
        "agent__service",
        "affecte_par",
    )

    if est_agent:
        # Un agent voit uniquement ses affectations.
        affectations = affectations.filter(
            agent=utilisateur
        )

    elif est_tresorier:
        # Le Trésorier voit toutes les affectations.
        pass

    else:
        # ACCUEIL ne gère pas les affectations.
        affectations = affectations.none()

    # ==========================================
    # 4. FILTRES DE RECHERCHE
    # ==========================================

    recherche = request.GET.get("q", "").strip()
    service_filtre = request.GET.get("service", "").strip()

    if recherche:
        affectations = affectations.filter(
            Q(courrier__reference__icontains=recherche)
            | Q(courrier__objet__icontains=recherche)
            | Q(agent__nom__icontains=recherche)
            | Q(agent__prenom__icontains=recherche)
        )

    if service_filtre and est_tresorier:
        affectations = affectations.filter(
            agent__service_id=service_filtre
        )

    # ==========================================
    # 5. STATISTIQUES
    # ==========================================

    aujourd_hui = timezone.localdate()

    total_affectations = affectations.count()

    affectations_jour = affectations.filter(
        date_affectation__date=aujourd_hui
    ).count()

    affectations_en_attente = affectations.filter(
        courrier__statut__in=["AFFECTE", "EN_COURS"]
    ).count()

    # ==========================================
    # 6. AGENTS DISPONIBLES
    # ==========================================

    agents = []

    if est_tresorier:
        agents = Utilisateur.objects.filter(
            role="AGENT",
            actif=True,
            service__isnull=False,
            service__actif=True,
        ).select_related("service").order_by(
            "nom", "prenom"
        )

    # ==========================================
    # 7. COURRIERS RÉCEPTIONNÉS PAR LE TG
    # ==========================================

    courriers_disponibles = Courrier.objects.none()

    if est_tresorier:

        courriers_disponibles = Courrier.objects.filter(
            transmissions__destinataire=utilisateur,
            transmissions__statut="RECU",
        ).exclude(
            affectations__date_fin__isnull=True
        ).distinct()

        # Les courriers déjà affectés activement
        # ne doivent plus être proposés.
        courriers_disponibles = courriers_disponibles.order_by(
            "-date_enregistrement"
        )

    # ==========================================
    # 8. CRÉATION D'UNE AFFECTATION
    # ==========================================

    if request.method == "POST":

        if not est_tresorier:
            return HttpResponseForbidden(
                "Seul le Trésorier Général peut affecter un courrier."
            )

        courrier_id = request.POST.get("courrier")
        agent_id = request.POST.get("agent")
        observation = request.POST.get("observation", "").strip()

        if not courrier_id or not agent_id:
            messages.error(
                request,
                "Veuillez sélectionner un courrier et un agent."
            )
            return redirect("core:module", module="affectations")

        try:

            with transaction.atomic():

                courrier = Courrier.objects.select_for_update().get(
                    id=courrier_id
                )

                agent = Utilisateur.objects.select_related(
                    "service"
                ).get(
                    id=agent_id,
                    role="AGENT",
                    actif=True,
                    service__isnull=False,
                    service__actif=True,
                )

                # Vérifier que le courrier a été réceptionné
                # par le Trésorier connecté.
                reception_confirmee = Transmission.objects.filter(
                    courrier=courrier,
                    destinataire=utilisateur,
                    statut="RECU",
                ).exists()

                if not reception_confirmee:
                    raise ValueError(
                        "Ce courrier n'a pas été réceptionné par votre compte."
                    )

                # Vérifier qu'il n'existe pas déjà une affectation active.
                affectation_active = Affectation.objects.filter(
                    courrier=courrier,
                    date_fin__isnull=True,
                ).exists()

                if affectation_active:
                    raise ValueError(
                        "Ce courrier possède déjà une affectation active."
                    )

                # Créer l'affectation.
                Affectation.objects.create(
                    courrier=courrier,
                    agent=agent,
                    affecte_par=utilisateur,
                    date_affectation=timezone.now(),
                    observation=observation,
                )

                # Mettre à jour le statut du courrier.
                courrier.statut = "AFFECTE"
                courrier.date_modification = timezone.now()
                courrier.save(
                    update_fields=["statut", "date_modification"]
                )

            messages.success(
                request,
                f"Le courrier {courrier.reference} a été affecté "
                f"à {agent.nom_complet} ({agent.service.nom})."
            )

        except (Courrier.DoesNotExist, Utilisateur.DoesNotExist):
            messages.error(
                request,
                "Le courrier ou l'agent sélectionné est introuvable "
                "ou indisponible."
            )

        except ValueError as erreur:
            messages.error(request, str(erreur))

        except Exception:
            messages.error(
                request,
                "Une erreur est survenue lors de l'enregistrement "
                "de l'affectation."
            )

        return redirect("core:module", module="affectations")

    # ==========================================
    # 9. SERVICES POUR LE FILTRE
    # ==========================================

    from core.models import Service

    services = Service.objects.filter(
        actif=True
    ).order_by("nom")

    # ==========================================
    # 10. CONTEXTE
    # ==========================================

    context = {
        "module": module,
        "information": information,

        "utilisateur_metier": utilisateur,
        "role_utilisateur": role,

        "affectations": affectations,
        "courriers_disponibles": courriers_disponibles,
        "agents": agents,
        "services": services,

        "peut_affecter": peut_affecter,

        "total_affectations": total_affectations,
        "affectations_jour": affectations_jour,
        "affectations_en_attente": affectations_en_attente,
    }

    return render(
        request,
        information["template"],
        context
    )
