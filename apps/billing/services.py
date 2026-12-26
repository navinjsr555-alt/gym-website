from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.utils import OperationalError, ProgrammingError
from django.utils import timezone

from apps.members.models import Member, MembershipPlan

from .models import Payment


def get_default_admission_fee() -> Decimal:
    """Return configured one-time admission fee (default ₹1,000.00)."""
    try:
        from apps.dashboard.models import GymSettings

        return GymSettings.get_solo().admission_fee
    except (OperationalError, ProgrammingError):
        return Decimal(str(getattr(settings, "ADMISSION_FEE", "1000.00")))


def compute_payment_amounts(
    *,
    plan,
    payment_type: str,
    custom_amount: Decimal | None = None,
    custom_admission_fee: Decimal | None = None,
) -> tuple[Decimal, Decimal, Decimal]:
    """
    Compute (plan_amount, admission_fee, total_amount).
    - NEW admission: plan.price + one-time admission fee (default ₹1,000).
      For Monthly (₹1,000) -> ₹1,000 + ₹1,000 = ₹2,000 total.
    - RENEWAL: plan.price only (admission_fee is strictly ₹0).
    - OTHER: custom amount with admission_fee ₹0.
    """
    if payment_type == Payment.PaymentType.NEW and plan is not None:
        plan_amt = Decimal(plan.price)
        adm_fee = (
            Decimal(custom_admission_fee)
            if custom_admission_fee is not None
            else get_default_admission_fee()
        )
        if adm_fee < 0:
            raise ValidationError("Admission fee cannot be negative.")
        total = plan_amt + adm_fee
        return plan_amt, adm_fee, total

    if payment_type == Payment.PaymentType.RENEWAL and plan is not None:
        plan_amt = Decimal(plan.price)
        return plan_amt, Decimal("0.00"), plan_amt

    total = Decimal(custom_amount or 0)
    return total, Decimal("0.00"), total


def compute_renewal_window(member: Member, duration_days: int, requested_start: date | None = None) -> tuple[date, date]:
    """
    Compute the effective (start_date, new_expiry_date) for a membership renewal:
    - If the member currently has a future/today expiry_date, extend from that expiry_date
      so no paid days are ever lost.
    - Otherwise, start from requested_start (if provided and >= today) or today.
    - New expiry = base + duration_days.
    """
    today = timezone.localdate()
    if requested_start and (not member.expiry_date or member.expiry_date < today):
        base_date = requested_start
    elif member.expiry_date and member.expiry_date >= today:
        base_date = member.expiry_date
    else:
        base_date = today

    new_expiry = base_date + timedelta(days=duration_days)
    effective_start = member.start_date if (member.expiry_date and member.expiry_date >= today and member.start_date) else base_date
    return effective_start, new_expiry


def approve_payment(payment_id: int, reviewer) -> Payment:
    """
    Atomically approve a pending payment and extend the linked member's expiry_date.
    Locks only the Payment row (of=("self",)) and locks the related Member separately
    to avoid PostgreSQL's "FOR UPDATE cannot be applied to the nullable side of an outer join" error.
    """
    with transaction.atomic():
        payment = Payment.objects.select_for_update(of=("self",)).get(pk=payment_id)
        if payment.status == Payment.Status.APPROVED:
            raise ValidationError("This payment has already been approved.")
        if payment.status == Payment.Status.REJECTED:
            raise ValidationError("Rejected payments cannot be approved directly. Submit a new request.")

        plan = (
            MembershipPlan.objects.filter(pk=payment.plan_id).first()
            if payment.plan_id
            else None
        )
        member = (
            Member.objects.select_for_update().filter(pk=payment.member_id).first()
            if payment.member_id
            else None
        )
        now = timezone.now()

        if (
            member is not None
            and plan is not None
            and payment.payment_type in {Payment.PaymentType.NEW, Payment.PaymentType.RENEWAL}
        ):
            start_date, new_expiry = compute_renewal_window(
                member=member,
                duration_days=plan.duration_days,
                requested_start=payment.requested_start_date,
            )
            member.plan = plan
            member.start_date = start_date
            member.expiry_date = new_expiry
            member.save(update_fields=["plan", "start_date", "expiry_date", "updated_at"])

            payment.applied_start_date = start_date
            payment.applied_expiry_date = new_expiry

        payment.status = Payment.Status.APPROVED
        payment.verified_by = reviewer
        payment.verified_at = now
        payment.rejection_reason = ""
        payment.save(
            update_fields=[
                "status",
                "verified_by",
                "verified_at",
                "rejection_reason",
                "applied_start_date",
                "applied_expiry_date",
                "updated_at",
            ]
        )
        return payment


def reject_payment(payment_id: int, reviewer, reason: str = "") -> Payment:
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment_id)
        if payment.status != Payment.Status.PENDING:
            raise ValidationError("Only pending payments can be rejected.")
        payment.status = Payment.Status.REJECTED
        payment.verified_by = reviewer
        payment.verified_at = timezone.now()
        payment.rejection_reason = reason.strip()[:255]
        payment.save(update_fields=["status", "verified_by", "verified_at", "rejection_reason", "updated_at"])
        return payment


def record_verified_payment(
    *,
    member: Member,
    plan,
    amount=None,
    method: str,
    payment_type: str,
    reviewer,
    utr_reference: str = "",
    notes: str = "",
    screenshot=None,
    requested_start_date=None,
    admission_fee=None,
) -> Payment:
    """
    Create and immediately approve a desk/cash/card payment in a single atomic transaction.
    Automatically enforces plan_amount + admission_fee on NEW admissions and admission_fee=0 on RENEWAL.
    """
    plan_amt, adm_fee, expected_total = compute_payment_amounts(
        plan=plan,
        payment_type=payment_type,
        custom_amount=Decimal(str(amount)) if amount is not None else None,
        custom_admission_fee=Decimal(str(admission_fee)) if admission_fee is not None else None,
    )
    actual_amount = Decimal(str(amount)) if amount is not None else expected_total
    if actual_amount <= 0:
        raise ValidationError("Payment amount must be greater than zero.")
    with transaction.atomic():
        payment = Payment.objects.create(
            member=member,
            plan=plan,
            plan_amount=plan_amt,
            admission_fee=adm_fee,
            amount=actual_amount,
            method=method,
            payment_type=payment_type,
            status=Payment.Status.PENDING,
            utr_reference=utr_reference,
            notes=notes,
            screenshot=screenshot,
            requested_start_date=requested_start_date,
        )
        return approve_payment(payment.pk, reviewer=reviewer)
