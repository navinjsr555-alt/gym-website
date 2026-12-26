from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import admin_required, staff_required

from .forms import CheckoutForm, ProductForm, ProductVariantForm, StockAdjustmentForm
from .models import CartItem, Category, Order, Product, ProductVariant, StockMovement
from .services import adjust_stock, place_order_from_cart, update_order_status


@login_required
def catalog_view(request):
    categories = Category.objects.all()
    selected_category = request.GET.get("category", "").strip()
    q = request.GET.get("q", "").strip()

    products = Product.objects.filter(is_active=True).select_related("category").prefetch_related("variants")
    if selected_category:
        products = products.filter(category__slug=selected_category)
    if q:
        products = products.filter(Q(name__icontains=q) | Q(brand__icontains=q) | Q(sku__icontains=q))

    return render(
        request,
        "store/catalog.html",
        {
            "categories": categories,
            "products": products,
            "selected_category": selected_category,
            "q": q,
        },
    )


@login_required
def product_detail_view(request, pk):
    product = get_object_or_404(Product.objects.select_related("category"), pk=pk)
    if not product.is_active and not request.user.is_staff_role:
        messages.error(request, "This product is currently unavailable.")
        return redirect("store:catalog")
    variants = product.variants.filter(is_active=True)
    return render(
        request,
        "store/product_detail.html",
        {"product": product, "variants": variants},
    )


@login_required
def add_to_cart_view(request, pk):
    if request.method != "POST":
        return redirect("store:product_detail", pk=pk)

    product = get_object_or_404(Product, pk=pk, is_active=True)
    variant_id = request.POST.get("variant_id", "").strip()
    try:
        quantity = int(request.POST.get("quantity", 1))
    except ValueError:
        quantity = 1
    if quantity < 1:
        quantity = 1

    variant = None
    if product.has_variants:
        if not variant_id.isdigit():
            messages.error(request, "Please select a flavor/size variant.")
            return redirect("store:product_detail", pk=pk)
        variant = get_object_or_404(ProductVariant, pk=int(variant_id), product=product, is_active=True)
        available = variant.stock_quantity
    else:
        available = product.stock_quantity

    existing = CartItem.objects.filter(user=request.user, product=product, variant=variant).first()
    new_qty = (existing.quantity if existing else 0) + quantity
    if new_qty > available:
        messages.error(request, f"Only {available} unit(s) available in stock.")
        return redirect(request.META.get("HTTP_REFERER") or "store:catalog")

    if existing:
        existing.quantity = new_qty
        existing.save(update_fields=["quantity"])
    else:
        CartItem.objects.create(user=request.user, product=product, variant=variant, quantity=quantity)

    messages.success(request, f"Added {quantity}x {product.name} to cart.")
    return redirect("store:cart")


@login_required
def cart_view(request):
    items = list(CartItem.objects.filter(user=request.user).select_related("product", "variant"))
    total = sum(item.line_total for item in items)

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                order = place_order_from_cart(
                    user=request.user,
                    payment_method=cd["payment_method"],
                    utr_reference=cd.get("utr_reference", ""),
                    notes=cd.get("notes", ""),
                )
                messages.success(
                    request,
                    f"Order {order.order_number} placed! Stock has been reserved atomically.",
                )
                return redirect("store:order_detail", pk=order.pk)
            except ValidationError as exc:
                messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
    else:
        form = CheckoutForm()

    return render(
        request,
        "store/cart.html",
        {"items": items, "total": total, "form": form},
    )


@login_required
def update_cart_item_view(request, item_id):
    if request.method == "POST":
        item = get_object_or_404(CartItem, pk=item_id, user=request.user)
        action = request.POST.get("action", "set")
        if action == "remove":
            item.delete()
            messages.info(request, "Item removed from cart.")
        else:
            try:
                qty = int(request.POST.get("quantity", item.quantity))
            except ValueError:
                qty = item.quantity
            if qty <= 0:
                item.delete()
            elif qty > item.available_stock:
                messages.error(request, f"Only {item.available_stock} unit(s) available.")
            else:
                item.quantity = qty
                item.save(update_fields=["quantity"])
    return redirect("store:cart")


@login_required
def order_list_view(request):
    status_filter = request.GET.get("status", "").strip()
    if request.user.is_staff_role:
        qs = Order.objects.select_related("user", "member", "status_updated_by").prefetch_related("items")
    else:
        qs = Order.objects.filter(user=request.user).prefetch_related("items")

    if status_filter in {c for c, _ in Order.Status.choices}:
        qs = qs.filter(status=status_filter)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "store/order_list.html",
        {"page_obj": page_obj, "orders": page_obj.object_list, "status_filter": status_filter},
    )


@login_required
def order_detail_view(request, pk):
    order = get_object_or_404(
        Order.objects.select_related("user", "member", "status_updated_by").prefetch_related("items"),
        pk=pk,
    )
    if not request.user.is_staff_role and order.user_id != request.user.id:
        messages.error(request, "You do not have permission to view this order.")
        return redirect("store:orders")
    return render(request, "store/order_detail.html", {"order": order})


@login_required
def update_order_status_view(request, pk):
    if request.method != "POST":
        return redirect("store:order_detail", pk=pk)

    order = get_object_or_404(Order, pk=pk)
    new_status = request.POST.get("status", "").strip()

    # Members can only cancel their own PENDING order
    if not request.user.is_staff_role:
        if order.user_id != request.user.id or new_status != Order.Status.CANCELLED or order.status != Order.Status.PENDING:
            messages.error(request, "You can only cancel your own pending orders.")
            return redirect("store:order_detail", pk=pk)

    try:
        updated = update_order_status(order_id=order.pk, new_status=new_status, actor=request.user)
        extra = " Stock has been automatically restored." if updated.status == Order.Status.CANCELLED else ""
        messages.success(request, f"Order {updated.order_number} updated to {updated.get_status_display()}.{extra}")
    except ValidationError as exc:
        messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
    return redirect("store:order_detail", pk=pk)


@admin_required
def inventory_view(request):
    q = request.GET.get("q", "").strip()
    low_only = request.GET.get("low", "") == "1"
    products = Product.objects.select_related("category").prefetch_related("variants")
    if q:
        products = products.filter(Q(name__icontains=q) | Q(sku__icontains=q) | Q(brand__icontains=q))
    product_list = list(products)
    if low_only:
        product_list = [p for p in product_list if p.is_low_stock]

    movements = StockMovement.objects.select_related("product", "variant", "performed_by", "reference_order")[:30]
    adjust_form = StockAdjustmentForm()
    return render(
        request,
        "store/inventory.html",
        {
            "products": product_list,
            "movements": movements,
            "adjust_form": adjust_form,
            "low_only": low_only,
            "q": q,
        },
    )


@admin_required
def product_create_view(request):
    if request.method == "POST":
        form = ProductForm(request.POST, request.FILES)
        if form.is_valid():
            product = form.save()
            if product.stock_quantity > 0:
                StockMovement.objects.create(
                    product=product,
                    delta=product.stock_quantity,
                    balance_after=product.stock_quantity,
                    reason=StockMovement.Reason.INITIAL,
                    note="Initial product creation",
                    performed_by=request.user,
                )
            messages.success(request, f"Product '{product.name}' created.")
            return redirect("store:inventory")
    else:
        form = ProductForm()
    return render(request, "store/product_form.html", {"form": form, "title": "Add Supplement Product"})


@admin_required
def product_edit_view(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == "POST":
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            form.save()
            messages.success(request, f"Product '{product.name}' updated.")
            return redirect("store:inventory")
    else:
        form = ProductForm(instance=product)
    variant_form = ProductVariantForm()
    variants = product.variants.all()
    return render(
        request,
        "store/product_form.html",
        {
            "form": form,
            "product": product,
            "variants": variants,
            "variant_form": variant_form,
            "title": f"Edit {product.name}",
        },
    )


@admin_required
def add_variant_view(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == "POST":
        form = ProductVariantForm(request.POST)
        if form.is_valid():
            variant = form.save(commit=False)
            variant.product = product
            variant.save()
            if variant.stock_quantity > 0:
                StockMovement.objects.create(
                    product=product,
                    variant=variant,
                    delta=variant.stock_quantity,
                    balance_after=variant.stock_quantity,
                    reason=StockMovement.Reason.INITIAL,
                    note=f"Added variant {variant.name}",
                    performed_by=request.user,
                )
            messages.success(request, f"Added variant '{variant.name}'.")
        else:
            messages.error(request, "Could not add variant. Check SKU uniqueness and fields.")
    return redirect("store:product_edit", pk=pk)


@admin_required
def adjust_stock_view(request, pk):
    if request.method != "POST":
        return redirect("store:inventory")
    product = get_object_or_404(Product, pk=pk)
    form = StockAdjustmentForm(request.POST)
    variant_id_raw = request.POST.get("variant_id", "").strip()
    variant_id = int(variant_id_raw) if variant_id_raw.isdigit() else None

    if form.is_valid():
        cd = form.cleaned_data
        delta = cd["quantity"] if cd["direction"] == "add" else -cd["quantity"]
        try:
            mv = adjust_stock(
                product_id=product.pk,
                variant_id=variant_id,
                delta=delta,
                reason=cd["reason"],
                note=cd.get("note", ""),
                performed_by=request.user,
            )
            messages.success(request, f"Stock updated. New balance: {mv.balance_after}.")
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
    else:
        messages.error(request, "Invalid stock adjustment values.")
    return redirect("store:inventory")
