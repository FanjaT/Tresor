
from django.shortcuts import render
from django.http import Http404


MODULES = {
    "affectations": {
        "titre": "Gestion des affectations",
        "description": "Gestion et suivi de l'affectation des courriers aux services.",
    },
    "transmissions": {
        "titre": "Gestion des transmissions",
        "description": "Suivi des transmissions et circulation des courriers.",
    },
    "archives": {
        "titre": "Gestion des archives",
        "description": "Classement et consultation des courriers archivés.",
    },
    "notifications": {
        "titre": "Notifications",
        "description": "Suivi des notifications de l'application.",
    },
    "historique": {
        "titre": "Historique",
        "description": "Consultation de l'historique des actions.",
    },
    "administration": {
        "titre": "Administration",
        "description": "Gestion des paramètres et des éléments de configuration.",
    },
    "parametres": {
    "titre": "Paramètres",
    "description": "Configuration générale et préférences de l'application OPTresor.",
    },
}


def module_view(request, module):
    information = MODULES.get(module)

    if information is None:
        raise Http404("Module introuvable.")

    return render(
        request,
        "core/module.html",
        {
            "module": module,
            "information": information,
        }
    )
