
from django.shortcuts import render
from django.contrib.auth.decorators import login_required

from core.models import Courrier, Archive, Historique


# ==========================================
# TABLEAU DE BORD
# ==========================================

@login_required(login_url="accounts:login")
def dashboard_view(request):

    # --------------------------------------------------
    # STATISTIQUES
    # --------------------------------------------------

    total_courriers = Courrier.objects.count()

    courriers_en_attente = Courrier.objects.filter(
        statut__icontains="attente"
    ).count()

    courriers_urgents = Courrier.objects.filter(
        priorite__icontains="urgent"
    ).count()

    courriers_archives = Archive.objects.count()

    # --------------------------------------------------
    # COURRIERS RECENTS
    # --------------------------------------------------

    courriers_recents = Courrier.objects.order_by(
        "-date_enregistrement"
    )[:8]

    # --------------------------------------------------
    # ACTIVITES RECENTES
    # --------------------------------------------------

    historiques_recents = (
        Historique.objects
        .select_related("utilisateur")
        .order_by("-date_action")[:5]
    )

    activites = []

    for historique in historiques_recents:

        utilisateur = historique.utilisateur

        nom_utilisateur = (
            f"{utilisateur.prenom or ''} {utilisateur.nom}"
        ).strip()

        activites.append({
            "utilisateur": nom_utilisateur,
            "action": historique.action,
            "date_action": historique.date_action,
        })

    # --------------------------------------------------
    # CONTEXTE
    # --------------------------------------------------

    context = {
        "total_courriers": total_courriers,
        "courriers_en_attente": courriers_en_attente,
        "courriers_urgents": courriers_urgents,
        "courriers_archives": courriers_archives,
        "courriers_recents": courriers_recents,
        "activites": activites,
    }

    return render(
        request,
        "dashboard/dashboard.html",
        context
    )

    # --------------------------------------------------

    total_courriers = Courrier.objects.count()

    courriers_en_attente = Courrier.objects.filter(
        statut__icontains="attente"
    ).count()

    courriers_urgents = Courrier.objects.filter(
        priorite__icontains="urgent"
    ).count()

    courriers_archives = Archive.objects.count()

    # --------------------------------------------------
    # COURRIERS RECENTS
    # --------------------------------------------------

    courriers_recents = Courrier.objects.order_by(
        "-date_enregistrement"
    )[:8]

    # --------------------------------------------------
    # ACTIVITES RECENTES
    # --------------------------------------------------

    historiques_recents = (
        Historique.objects
        .select_related("utilisateur")
        .order_by("-date_action")[:5]
    )

    activites = []

    for historique in historiques_recents:

        utilisateur = historique.utilisateur

        nom_utilisateur = (
            f"{utilisateur.prenom or ''} {utilisateur.nom}"
        ).strip()

        activites.append({
            "utilisateur": nom_utilisateur,
            "action": historique.action,
            "date_action": historique.date_action,
        })

    # --------------------------------------------------
    # CONTEXTE
    # --------------------------------------------------

    context = {
        "total_courriers": total_courriers,
        "courriers_en_attente": courriers_en_attente,
        "courriers_urgents": courriers_urgents,
        "courriers_archives": courriers_archives,
        "courriers_recents": courriers_recents,
        "activites": activites,
    }

    return render(
        request,
        "dashboard/dashboard.html",
        context
    )
