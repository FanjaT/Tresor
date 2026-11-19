
from django.urls import path
from . import views

app_name = "courriers"

urlpatterns = [
    path("", views.liste_courriers, name="liste"),
]
