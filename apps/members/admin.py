from django.contrib import admin

from .models import Member, MemberSequence, MembershipPlan


@admin.register(MembershipPlan)
class MembershipPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "duration_days", "price", "is_active", "display_order")
    list_filter = ("is_active",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ("member_id", "full_name", "phone", "plan", "expiry_date", "is_suspended")
    list_filter = ("is_suspended", "plan", "gender")
    search_fields = ("member_id", "full_name", "phone", "email")
    autocomplete_fields = ("user",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(MemberSequence)
class MemberSequenceAdmin(admin.ModelAdmin):
    list_display = ("year", "last_number")
