
from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path("admin/", admin.site.urls),

    path("", include("dashboard.urls", namespace="dashboard")),
    path("courriers/", include("courriers.urls", namespace="courriers")),
    path("modules/", include("core.urls", namespace="core")),
]
