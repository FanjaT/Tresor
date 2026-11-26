
from django.contrib import admin
from django.contrib.auth.models import User
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import UserProfile


# ==========================================
# ADMINISTRATION DES PROFILS
# ==========================================

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):

    list_display = (
        "user",
        "get_nom_complet",
        "role",
        "date_creation",
    )

    list_filter = (
        "role",
        "date_creation",
    )

    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
    )

    readonly_fields = (
        "date_creation",
    )

    ordering = (
        "user__last_name",
        "user__first_name",
    )

    @admin.display(description="Nom complet")
    def get_nom_complet(self, obj):
        return f"{obj.user.last_name} {obj.user.first_name}"


# ==========================================
# PROFIL INTEGRE DANS USER DJANGO
# ==========================================

class UserProfileInline(admin.StackedInline):

    model = UserProfile
    can_delete = False
    extra = 0

    readonly_fields = (
        "date_creation",
    )


# ==========================================
# ADMINISTRATION DES UTILISATEURS
# ==========================================

class CustomUserAdmin(BaseUserAdmin):

    inlines = (UserProfileInline,)

    list_display = (
        "username",
        "last_name",
        "first_name",
        "is_active",
        "is_staff",
        "is_superuser",
    )

    list_filter = (
        "is_active",
        "is_staff",
        "is_superuser",
    )

    search_fields = (
        "username",
        "first_name",
        "last_name",
    )


# Remplacer l'administration User par notre version
admin.site.unregister(User)
admin.site.register(User, CustomUserAdmin)
