from django.contrib import admin

from .models import Attendance


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("member", "check_in_at", "check_out_at", "method", "was_expired", "recorded_by")
    list_filter = ("method", "was_expired", "check_in_at")
    search_fields = ("member__member_id", "member__full_name", "member__phone")
    autocomplete_fields = ("member", "recorded_by")
