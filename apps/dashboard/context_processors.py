from decimal import Decimal

from django.conf import settings
from django.db.models import F, Sum
from django.db.utils import OperationalError, ProgrammingError

from apps.billing.models import Payment
from apps.store.models import CartItem, Order, Product, ProductVariant

from .models import GymSettings


def gym_branding_and_badges(request):
    gym_name = settings.GYM_NAME
    tagline = settings.GYM_TAGLINE
    phone = settings.GYM_PHONE
    email = settings.GYM_EMAIL
    address = settings.GYM_ADDRESS
    upi_id = settings.GYM_UPI_ID
    upi_name = settings.GYM_UPI_NAME
    upi_qr_url = ""
    admission_fee = Decimal(str(getattr(settings, "ADMISSION_FEE", "1000.00")))

    try:
        cfg = GymSettings.get_solo()
        gym_name = cfg.gym_name or gym_name
        tagline = cfg.tagline
        phone = cfg.phone
        email = cfg.email
        address = cfg.address
        upi_id = cfg.upi_id
        upi_name = cfg.upi_name
        upi_qr_url = cfg.upi_qr_image.url if cfg.upi_qr_image else ""
        admission_fee = cfg.admission_fee
    except (OperationalError, ProgrammingError):
        pass

    context = {
        "GYM_NAME": gym_name,
        "GYM_TAGLINE": tagline,
        "GYM_PHONE": phone,
        "GYM_EMAIL": email,
        "GYM_ADDRESS": address,
        "GYM_UPI_ID": upi_id,
        "GYM_UPI_NAME": upi_name,
        "GYM_UPI_QR_URL": upi_qr_url,
        "ADMISSION_FEE": admission_fee,
        "CURRENCY": settings.CURRENCY_SYMBOL,
        "EXPIRING_SOON_DAYS": settings.EXPIRING_SOON_DAYS,
        "nav_pending_payments": 0,
        "nav_pending_orders": 0,
        "nav_low_stock": 0,
        "nav_cart_count": 0,
    }
    if request.user.is_authenticated:
        cart_sum = CartItem.objects.filter(user=request.user).aggregate(total=Sum("quantity"))["total"]
        context["nav_cart_count"] = cart_sum or 0
        if getattr(request.user, "is_staff_role", False):
            context["nav_pending_payments"] = Payment.objects.filter(status=Payment.Status.PENDING).count()
            context["nav_pending_orders"] = Order.objects.filter(status=Order.Status.PENDING).count()
            low_simple = Product.objects.filter(
                is_active=True, variants__isnull=True, stock_quantity__lte=F("low_stock_threshold")
            ).count()
            low_variant_products = (
                ProductVariant.objects.filter(
                    is_active=True,
                    product__is_active=True,
                    stock_quantity__lte=F("low_stock_threshold"),
                )
                .values("product_id")
                .distinct()
                .count()
            )
            context["nav_low_stock"] = low_simple + low_variant_products
    return context
