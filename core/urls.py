
from django.urls import path
from . import views

app_name = "core"

urlpatterns = [
    path("<str:module>/", views.module_view, name="module"),
]
