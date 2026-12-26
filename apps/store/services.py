from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import CartItem, Order, OrderItem, Product, ProductVariant, StockMovement


def adjust_stock(
    *,
    product_id: int,
    delta: int,
    reason: str,
    performed_by=None,
    variant_id: int | None = None,
    note: str = "",
    reference_order: Order | None = None,
) -> StockMovement:
    """
    Atomically adjust stock for a product or variant using row-level locking
    and record an immutable StockMovement audit entry.
    """
    if delta == 0:
        raise ValidationError("Stock adjustment delta cannot be zero.")

    with transaction.atomic():
        product = Product.objects.select_for_update().get(pk=product_id)
        variant = None
        if variant_id is not None:
            variant = ProductVariant.objects.select_for_update().get(pk=variant_id, product=product)
            new_balance = variant.stock_quantity + delta
            if new_balance < 0:
                raise ValidationError(
                    f"Insufficient stock for {product.name} ({variant.name}). Available: {variant.stock_quantity}."
                )
            variant.stock_quantity = new_balance
            variant.save(update_fields=["stock_quantity"])
        else:
            new_balance = product.stock_quantity + delta
            if new_balance < 0:
                raise ValidationError(
                    f"Insufficient stock for {product.name}. Available: {product.stock_quantity}."
                )
            product.stock_quantity = new_balance
            product.save(update_fields=["stock_quantity", "updated_at"])

        return StockMovement.objects.create(
            product=product,
            variant=variant,
            delta=delta,
            balance_after=new_balance,
            reason=reason,
            note=note.strip()[:255],
            reference_order=reference_order,
            performed_by=performed_by,
        )


def place_order_from_cart(*, user, payment_method: str = Order.PaymentMethod.UPI_QR, utr_reference: str = "", notes: str = "") -> Order:
    """
    Atomically convert the user's cart into an Order:
    - Locks all referenced Product/ProductVariant rows in deterministic ID order to avoid deadlocks.
    - Verifies sufficient stock for every line item before deducting any stock.
    - Deducts stock and writes SALE StockMovement audit rows.
    - Clears the user's cart.
    """
    with transaction.atomic():
        cart_items = list(
            CartItem.objects.select_related("product", "variant")
            .filter(user=user)
            .order_by("product_id", "variant_id")
        )
        if not cart_items:
            raise ValidationError("Your cart is empty.")

        product_ids = sorted({item.product_id for item in cart_items})
        variant_ids = sorted({item.variant_id for item in cart_items if item.variant_id is not None})

        locked_products = {
            p.pk: p for p in Product.objects.select_for_update().filter(pk__in=product_ids).order_by("pk")
        }
        locked_variants = {
            v.pk: v for v in ProductVariant.objects.select_for_update().filter(pk__in=variant_ids).order_by("pk")
        }

        # Validate all items before writing anything
        validated_lines = []
        total_amount = Decimal("0.00")
        for item in cart_items:
            product = locked_products.get(item.product_id)
            if not product or not product.is_active:
                raise ValidationError(f"Product '{item.product.name}' is no longer available.")

            if item.variant_id:
                variant = locked_variants.get(item.variant_id)
                if not variant or not variant.is_active:
                    raise ValidationError(f"Variant for '{product.name}' is no longer available.")
                if variant.stock_quantity < item.quantity:
                    raise ValidationError(
                        f"Only {variant.stock_quantity} left for {product.name} ({variant.name})."
                    )
                unit_price = variant.unit_price
                sku = variant.sku
                variant_name = variant.name
            else:
                if product.has_variants:
                    raise ValidationError(f"Please select a variant for '{product.name}'.")
                if product.stock_quantity < item.quantity:
                    raise ValidationError(
                        f"Only {product.stock_quantity} left for {product.name}."
                    )
                variant = None
                unit_price = product.price
                sku = product.sku
                variant_name = ""

            line_total = unit_price * item.quantity
            total_amount += line_total
            validated_lines.append((product, variant, item.quantity, unit_price, line_total, sku, variant_name))

        member_profile = getattr(user, "member_profile", None)
        order = Order.objects.create(
            user=user,
            member=member_profile,
            status=Order.Status.PENDING,
            total_amount=total_amount,
            payment_method=payment_method,
            utr_reference=utr_reference,
            notes=notes,
        )

        for product, variant, qty, unit_price, line_total, sku, variant_name in validated_lines:
            OrderItem.objects.create(
                order=order,
                product=product,
                variant=variant,
                product_name=product.name,
                variant_name=variant_name,
                sku=sku,
                unit_price=unit_price,
                quantity=qty,
                line_total=line_total,
            )
            if variant is not None:
                variant.stock_quantity -= qty
                variant.save(update_fields=["stock_quantity"])
                balance_after = variant.stock_quantity
            else:
                product.stock_quantity -= qty
                product.save(update_fields=["stock_quantity", "updated_at"])
                balance_after = product.stock_quantity

            StockMovement.objects.create(
                product=product,
                variant=variant,
                delta=-qty,
                balance_after=balance_after,
                reason=StockMovement.Reason.SALE,
                note=f"Order {order.order_number}",
                reference_order=order,
                performed_by=user,
            )

        CartItem.objects.filter(user=user).delete()
        return order


def update_order_status(*, order_id: int, new_status: str, actor) -> Order:
    """
    Transition an order's status inside a transaction.
    Moving to CANCELLED automatically restores stock exactly once (guarded by stock_restored flag).
    """
    valid_statuses = {choice for choice, _ in Order.Status.choices}
    if new_status not in valid_statuses:
        raise ValidationError("Invalid order status.")

    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order_id)
        if order.status == new_status:
            return order
        if order.status == Order.Status.CANCELLED:
            raise ValidationError("Cancelled orders cannot be reopened once stock is restored.")
        if order.status == Order.Status.DELIVERED and new_status != Order.Status.DELIVERED:
            raise ValidationError("Delivered orders cannot be changed or cancelled.")

        if new_status == Order.Status.CANCELLED and not order.stock_restored:
            items = list(order.items.select_related("product", "variant").order_by("product_id", "variant_id"))
            product_ids = sorted({i.product_id for i in items})
            variant_ids = sorted({i.variant_id for i in items if i.variant_id is not None})

            locked_products = {
                p.pk: p for p in Product.objects.select_for_update().filter(pk__in=product_ids).order_by("pk")
            }
            locked_variants = {
                v.pk: v for v in ProductVariant.objects.select_for_update().filter(pk__in=variant_ids).order_by("pk")
            }

            for item in items:
                product = locked_products[item.product_id]
                if item.variant_id and item.variant_id in locked_variants:
                    variant = locked_variants[item.variant_id]
                    variant.stock_quantity += item.quantity
                    variant.save(update_fields=["stock_quantity"])
                    balance_after = variant.stock_quantity
                else:
                    variant = None
                    product.stock_quantity += item.quantity
                    product.save(update_fields=["stock_quantity", "updated_at"])
                    balance_after = product.stock_quantity

                StockMovement.objects.create(
                    product=product,
                    variant=variant,
                    delta=item.quantity,
                    balance_after=balance_after,
                    reason=StockMovement.Reason.ORDER_CANCELLED,
                    note=f"Cancelled {order.order_number}",
                    reference_order=order,
                    performed_by=actor,
                )
            order.stock_restored = True

        order.status = new_status
        order.status_updated_by = actor
        order.save(update_fields=["status", "stock_restored", "status_updated_by", "updated_at"])
        return order
