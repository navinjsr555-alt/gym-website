from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User

from .models import CartItem, Category, Order, Product, ProductVariant, StockMovement
from .services import adjust_stock, place_order_from_cart, update_order_status


class StoreInventoryAndOrderTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="store_admin", password="password123", role=User.Role.ADMIN
        )
        self.member_user = User.objects.create_user(
            username="buyer", password="password123", role=User.Role.MEMBER
        )
        self.cat_protein = Category.objects.create(name="Protein")
        self.cat_creatine = Category.objects.create(name="Creatine")

        self.creatine = Product.objects.create(
            category=self.cat_creatine,
            name="Creatine Mono 250g",
            sku="CREA-250",
            price=Decimal("900.00"),
            stock_quantity=10,
            low_stock_threshold=3,
        )
        self.whey = Product.objects.create(
            category=self.cat_protein,
            name="Whey Isolate",
            sku="WHEY-BASE",
            price=Decimal("3200.00"),
            stock_quantity=0,
            low_stock_threshold=3,
        )
        self.variant_choc = ProductVariant.objects.create(
            product=self.whey,
            name="Chocolate 1kg",
            sku="WHEY-CHOC-1KG",
            price_override=Decimal("3400.00"),
            stock_quantity=5,
            low_stock_threshold=2,
        )

    def test_order_deducts_stock_atomically_and_logs_audit(self):
        CartItem.objects.create(user=self.member_user, product=self.creatine, quantity=3)
        CartItem.objects.create(
            user=self.member_user, product=self.whey, variant=self.variant_choc, quantity=2
        )

        order = place_order_from_cart(user=self.member_user, payment_method=Order.PaymentMethod.UPI_QR)

        self.creatine.refresh_from_db()
        self.variant_choc.refresh_from_db()

        self.assertEqual(self.creatine.stock_quantity, 7)
        self.assertEqual(self.variant_choc.stock_quantity, 3)
        self.assertEqual(order.total_amount, Decimal("9500.00"))
        self.assertEqual(CartItem.objects.filter(user=self.member_user).count(), 0)
        self.assertEqual(
            StockMovement.objects.filter(reference_order=order, reason=StockMovement.Reason.SALE).count(),
            2,
        )

    def test_order_rolls_back_all_items_if_one_item_insufficient(self):
        CartItem.objects.create(user=self.member_user, product=self.creatine, quantity=2)
        CartItem.objects.create(
            user=self.member_user, product=self.whey, variant=self.variant_choc, quantity=9
        )

        with self.assertRaises(ValidationError):
            place_order_from_cart(user=self.member_user)

        self.creatine.refresh_from_db()
        self.variant_choc.refresh_from_db()

        # Nothing deducted, cart preserved
        self.assertEqual(self.creatine.stock_quantity, 10)
        self.assertEqual(self.variant_choc.stock_quantity, 5)
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(CartItem.objects.filter(user=self.member_user).count(), 2)

    def test_cancel_order_restores_stock_exactly_once(self):
        CartItem.objects.create(user=self.member_user, product=self.creatine, quantity=4)
        CartItem.objects.create(
            user=self.member_user, product=self.whey, variant=self.variant_choc, quantity=2
        )
        order = place_order_from_cart(user=self.member_user)

        update_order_status(order_id=order.pk, new_status=Order.Status.CANCELLED, actor=self.admin)
        self.creatine.refresh_from_db()
        self.variant_choc.refresh_from_db()
        order.refresh_from_db()

        self.assertTrue(order.stock_restored)
        self.assertEqual(self.creatine.stock_quantity, 10)
        self.assertEqual(self.variant_choc.stock_quantity, 5)
        self.assertEqual(
            StockMovement.objects.filter(
                reference_order=order, reason=StockMovement.Reason.ORDER_CANCELLED
            ).count(),
            2,
        )

        # Calling cancel again is a safe no-op and never double-restores
        update_order_status(order_id=order.pk, new_status=Order.Status.CANCELLED, actor=self.admin)
        self.creatine.refresh_from_db()
        self.assertEqual(self.creatine.stock_quantity, 10)

    def test_adjust_stock_blocks_negative_and_records_audit(self):
        mv = adjust_stock(
            product_id=self.creatine.pk,
            delta=5,
            reason=StockMovement.Reason.RESTOCK,
            performed_by=self.admin,
            note="Supplier PO-12",
        )
        self.assertEqual(mv.balance_after, 15)

        with self.assertRaises(ValidationError):
            adjust_stock(
                product_id=self.creatine.pk,
                delta=-20,
                reason=StockMovement.Reason.DAMAGE,
                performed_by=self.admin,
            )

        self.creatine.refresh_from_db()
        self.assertEqual(self.creatine.stock_quantity, 15)

    def test_member_cannot_access_inventory_admin(self):
        self.client.force_login(self.member_user)
        res = self.client.get(reverse("store:inventory"))
        self.assertEqual(res.status_code, 302)
