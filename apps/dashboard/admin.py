from django.contrib import admin

from .models import GymEquipment, GymGalleryPhoto, GymProfile, GymSettings, GymTrainer, GymTrainingVideo


@admin.register(GymProfile)
class GymProfileAdmin(admin.ModelAdmin):
    list_display = ("gym_name", "owner_name", "updated_at")

    def has_add_permission(self, request):
        return not GymProfile.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GymGalleryPhoto)
class GymGalleryPhotoAdmin(admin.ModelAdmin):
    list_display = ("caption", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")


@admin.register(GymEquipment)
class GymEquipmentAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")
    search_fields = ("name", "category")


@admin.register(GymTrainer)
class GymTrainerAdmin(admin.ModelAdmin):
    list_display = ("name", "title", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")
    search_fields = ("name", "title")


@admin.register(GymTrainingVideo)
class GymTrainingVideoAdmin(admin.ModelAdmin):
    list_display = ("title", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")
    search_fields = ("title",)


@admin.register(GymSettings)
class GymSettingsAdmin(admin.ModelAdmin):
    list_display = ("gym_name", "upi_id", "upi_name", "admission_fee", "updated_at")

    def has_add_permission(self, request):
        return not GymSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
