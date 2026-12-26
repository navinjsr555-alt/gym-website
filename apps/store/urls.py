from django.urls import path

from . import views

app_name = "store"

urlpatterns = [
    path("", views.catalog_view, name="catalog"),
    path("product/<int:pk>/", views.product_detail_view, name="product_detail"),
    path("product/<int:pk>/add-to-cart/", views.add_to_cart_view, name="add_to_cart"),
    path("cart/", views.cart_view, name="cart"),
    path("cart/item/<int:item_id>/update/", views.update_cart_item_view, name="cart_update"),
    path("orders/", views.order_list_view, name="orders"),
    path("orders/<int:pk>/", views.order_detail_view, name="order_detail"),
    path("orders/<int:pk>/status/", views.update_order_status_view, name="order_status"),
    # Admin inventory management
    path("inventory/", views.inventory_view, name="inventory"),
    path("inventory/new/", views.product_create_view, name="product_create"),
    path("inventory/<int:pk>/edit/", views.product_edit_view, name="product_edit"),
    path("inventory/<int:pk>/variants/add/", views.add_variant_view, name="add_variant"),
    path("inventory/<int:pk>/adjust/", views.adjust_stock_view, name="adjust_stock"),
]
