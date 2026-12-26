from django.contrib import admin

from .models import GymSettings


@admin.register(GymSettings)
class GymSettingsAdmin(admin.ModelAdmin):
    list_display = ("gym_name", "upi_id", "upi_name", "admission_fee", "updated_at")

    def has_add_permission(self, request):
        return not GymSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
