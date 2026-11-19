from django.shortcuts import render
from django.db.models import Q

from core.models import Courrier


def liste_courriers(request):
    courriers = Courrier.objects.all().select_related("service")

    # Recherche
    recherche = request.GET.get("q", "").strip()

    if recherche:
        courriers = courriers.filter(
            Q(reference__icontains=recherche)
            | Q(objet__icontains=recherche)
            | Q(expediteur_externe__icontains=recherche)
            | Q(destinataire_externe__icontains=recherche)
        )

    # Filtres
    type_courrier = request.GET.get("type", "").strip()
    priorite = request.GET.get("priorite", "").strip()
    statut = request.GET.get("statut", "").strip()

    if type_courrier:
        courriers = courriers.filter(type=type_courrier)

    if priorite:
        courriers = courriers.filter(priorite=priorite)

    if statut:
        courriers = courriers.filter(statut=statut)

    courriers = courriers.order_by("-date_enregistrement")

    # Valeurs existantes dans la base pour les filtres
    types_disponibles = (
        Courrier.objects
        .values_list("type", flat=True)
        .distinct()
        .order_by("type")
    )

    priorites_disponibles = (
        Courrier.objects
        .values_list("priorite", flat=True)
        .distinct()
        .order_by("priorite")
    )

    statuts_disponibles = (
        Courrier.objects
        .values_list("statut", flat=True)
        .distinct()
        .order_by("statut")
    )

    context = {
        "courriers": courriers,
        "recherche": recherche,
        "type_selectionne": type_courrier,
        "priorite_selectionnee": priorite,
        "statut_selectionne": statut,
        "types_disponibles": types_disponibles,
        "priorites_disponibles": priorites_disponibles,
        "statuts_disponibles": statuts_disponibles,
        "total_courriers": Courrier.objects.count(),
    }

    return render(request, "courriers/liste.html", context)
