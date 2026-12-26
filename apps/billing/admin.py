from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("receipt_number", "member", "payment_type", "plan", "plan_amount", "admission_fee", "amount", "method", "status", "utr_reference", "paid_at", "verified_by")
    list_filter = ("status", "method", "payment_type", "paid_at")
    search_fields = ("receipt_number", "utr_reference", "member__member_id", "member__full_name", "member__phone")
    autocomplete_fields = ("member", "verified_by")
    readonly_fields = ("receipt_number", "applied_start_date", "applied_expiry_date", "verified_at", "created_at", "updated_at")
