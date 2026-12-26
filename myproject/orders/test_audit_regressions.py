"""Test hồi quy cho đợt sửa lỗi audit L1–L12 (đặt hàng → điều phối → chi nhánh → giao hàng)."""

import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import BranchMembership
from branches.models import Branch, Ingredient
from .models import (
    BranchProductAvailability,
    Cart,
    CartItem,
    DineInOrder,
    DineInOrderItem,
    DispatchLog,
    Order,
    OrderItem,
    PaymentTransaction,
    Product,
    ProductIngredient,
    Table,
)

User = get_user_model()

VALID_ORDER_PAYLOAD = {
    "recipient_name": "Khách Regression",
    "recipient_phone": "0912345678",
    "delivery_address": "12 Phố Huế, Hà Nội",
    "delivery_lat": 21.035,
    "delivery_lng": 105.815,
    "note": "",
    "payment_method": "cod",
}


class AuditBaseMixin:
    def post_json(self, url, payload=None):
        return self.client.post(
            url, data=json.dumps(payload if payload is not None else {}),
            content_type="application/json",
        )

    def patch_json(self, url, payload=None):
        return self.client.patch(
            url, data=json.dumps(payload if payload is not None else {}),
            content_type="application/json",
        )

    def delete_json(self, url, payload=None):
        return self.client.delete(
            url, data=json.dumps(payload if payload is not None else {}),
            content_type="application/json",
        )


class ClaimEligibilityRegressionTests(AuditBaseMixin, TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(
            name="Miêu Quán Cầu Giấy", address="Hà Nội", max_capacity=20,
        )
        self.customer = User.objects.create_user(
            username="reg-customer", password="pw123456", role="customer",
        )
        self.staff = User.objects.create_user(
            username="reg-staff", password="pw123456", role="branch_staff",
        )
        BranchMembership.objects.create(user=self.staff, branch=self.branch)
        self.product = Product.objects.create(
            code="reg-dish", name="Cơm gà", category="com", price=30000,
        )
        self.ingredient = Ingredient.objects.create(
            branch=self.branch, name="Thịt", unit="kg",
            quantity=Decimal("10"), min_quantity=Decimal("1"), unit_price=100000,
        )
        ProductIngredient.objects.create(
            product=self.product, ingredient_name="Thịt",
            quantity_per_portion=Decimal("2"), unit="kg",
        )

    def create_order(self, **kwargs):
        defaults = {
            "customer": self.customer,
            "payment_method": Order.PaymentMethod.CASH,
            "recipient_name": "Khách",
            "recipient_phone": "0912345678",
            "delivery_address": "Hà Nội",
            "subtotal": 30000,
            "delivery_fee": 15000,
            "total": 45000,
        }
        defaults.update(kwargs)
        return Order.objects.create(**defaults)

    def add_item(self, order, quantity=1):
        return OrderItem.objects.create(
            order=order, product=self.product, product_code=self.product.code,
            product_name=self.product.name, unit_price=self.product.price,
            quantity=quantity,
        )

    def test_claim_rejected_when_branch_paused(self):
        order = self.create_order()
        self.add_item(order)
        self.branch.is_accepting_orders = False
        self.branch.save(update_fields=["is_accepting_orders"])
        self.client.force_login(self.staff)
        response = self.post_json(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(response.status_code, 409)
        self.assertIn("tạm ngưng", response.json()["error"])
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertIsNone(order.branch)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("10"))

    def test_claim_rejected_when_branch_overloaded(self):
        self.branch.max_capacity = 1
        self.branch.save(update_fields=["max_capacity"])
        self.create_order(branch=self.branch, status=Order.Status.CONFIRMED)
        order = self.create_order()
        self.add_item(order)
        self.client.force_login(self.staff)
        response = self.post_json(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(response.status_code, 409)
        self.assertIn("đủ tải", response.json()["error"])
        order.refresh_from_db()
        self.assertIsNone(order.branch)
        self.assertEqual(order.status, Order.Status.PENDING)

    def test_claim_rejected_outside_radius(self):
        self.branch.latitude = Decimal("21.034500")
        self.branch.longitude = Decimal("105.814200")
        self.branch.save(update_fields=["latitude", "longitude"])
        order = self.create_order(
            delivery_lat=Decimal("10.776900"), delivery_lng=Decimal("106.700900"),
        )
        self.add_item(order)
        self.client.force_login(self.staff)
        response = self.post_json(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(response.status_code, 409)
        self.assertIn("bán kính", response.json()["error"])
        order.refresh_from_db()
        self.assertIsNone(order.branch)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("10"))

    def test_claim_skips_radius_when_branch_missing_coordinates(self):
        order = self.create_order(
            delivery_lat=Decimal("10.776900"), delivery_lng=Decimal("106.700900"),
        )
        self.add_item(order)
        self.client.force_login(self.staff)
        response = self.post_json(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.branch, self.branch)

    def test_claim_rejected_insufficient_ingredients_without_negative_stock(self):
        order = self.create_order()
        self.add_item(order, quantity=6)  # cần 12kg > 10kg
        self.client.force_login(self.staff)
        response = self.post_json(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(response.status_code, 409)
        self.assertIn("nguyên liệu", response.json()["error"])
        self.assertIn("Thịt", response.json()["error"])
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertIsNone(order.branch)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("10"))
        self.assertFalse(BranchProductAvailability.objects.filter(branch=self.branch).exists())

    def test_claim_rejected_when_product_manually_off_then_succeeds_when_on(self):
        availability = BranchProductAvailability.objects.create(
            branch=self.branch, product=self.product,
            status=BranchProductAvailability.Status.OUT_OF_STOCK,
        )
        order = self.create_order()
        self.add_item(order)
        self.client.force_login(self.staff)
        blocked = self.post_json(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(blocked.status_code, 409)
        self.assertIn("tạm hết", blocked.json()["error"])
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("10"))

        availability.status = BranchProductAvailability.Status.AVAILABLE
        availability.save(update_fields=["status"])
        claimed = self.post_json(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(claimed.status_code, 200)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("8"))
        availability.refresh_from_db()
        self.assertEqual(availability.status, BranchProductAvailability.Status.AVAILABLE)

    def test_claim_deducts_exactly_and_refreshes_availability_to_low_and_off(self):
        self.ingredient.quantity = Decimal("4")
        self.ingredient.save(update_fields=["quantity"])
        order = self.create_order()
        self.add_item(order, quantity=2)  # cần 4kg → còn 0
        self.client.force_login(self.staff)
        response = self.post_json(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(response.status_code, 200)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("0"))
        availability = BranchProductAvailability.objects.get(
            branch=self.branch, product=self.product,
        )
        self.assertEqual(availability.status, BranchProductAvailability.Status.OUT_OF_STOCK)


class AvailabilitySyncRegressionTests(AuditBaseMixin, TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Chi nhánh 1", address="Hà Nội")
        self.branch2 = Branch.objects.create(name="Chi nhánh 2", address="Hà Nội")
        self.staff = User.objects.create_user(
            username="sync-staff", password="pw123456", role="branch_staff",
        )
        BranchMembership.objects.create(user=self.staff, branch=self.branch)
        self.customer = User.objects.create_user(
            username="sync-customer", password="pw123456", role="customer",
        )
        self.product = Product.objects.create(
            code="sync-dish", name="Cơm gà", category="com", price=30000,
        )
        self.ingredient = Ingredient.objects.create(
            branch=self.branch, name="Thịt", unit="kg",
            quantity=Decimal("0"), min_quantity=Decimal("1"), unit_price=100000,
        )
        ProductIngredient.objects.create(
            product=self.product, ingredient_name="Thịt",
            quantity_per_portion=Decimal("2"), unit="kg",
        )

    def inventory(self, action, qty):
        return self.post_json(reverse("branch_inventory_save"), {
            "items": [{
                "id": self.ingredient.id, "action": action, "qty": qty, "price": 100000,
            }],
            "note": "test",
        })

    def get_availability(self, branch=None):
        return BranchProductAvailability.objects.get(
            branch=branch or self.branch, product=self.product,
        )

    def test_inventory_save_syncs_on_low_off_and_reenables(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.inventory("add", 10).status_code, 200)  # 10 - 2 = 8 > 1
        self.assertEqual(
            self.get_availability().status, BranchProductAvailability.Status.AVAILABLE,
        )
        self.assertEqual(self.inventory("sub", 7).status_code, 200)  # 3 - 2 = 1 <= 1
        self.assertEqual(
            self.get_availability().status, BranchProductAvailability.Status.LOW,
        )
        self.assertEqual(self.inventory("sub", 2).status_code, 200)  # 1 < 2
        self.assertEqual(
            self.get_availability().status, BranchProductAvailability.Status.OUT_OF_STOCK,
        )
        self.assertEqual(self.inventory("add", 5).status_code, 200)  # 6 - 2 = 4 > 1
        self.assertEqual(
            self.get_availability().status, BranchProductAvailability.Status.AVAILABLE,
        )

    def test_inventory_sub_clamps_to_zero_and_marks_out_of_stock(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.inventory("add", 5).status_code, 200)
        self.assertEqual(self.inventory("sub", 99).status_code, 200)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("0"))
        self.assertEqual(
            self.get_availability().status, BranchProductAvailability.Status.OUT_OF_STOCK,
        )

    def test_ingredient_patch_refreshes_availability(self):
        self.client.force_login(self.staff)
        self.inventory("add", 10)
        url = reverse("branch_ingredient_detail", args=[self.ingredient.id])
        self.assertEqual(self.patch_json(url, {"quantity": 1}).status_code, 200)
        self.assertEqual(
            self.get_availability().status, BranchProductAvailability.Status.OUT_OF_STOCK,
        )
        self.assertEqual(self.patch_json(url, {"quantity": 10}).status_code, 200)
        self.assertEqual(
            self.get_availability().status, BranchProductAvailability.Status.AVAILABLE,
        )

    def test_recipe_update_refreshes_all_active_branches(self):
        Ingredient.objects.create(
            branch=self.branch2, name="Thịt", unit="kg",
            quantity=Decimal("3"), min_quantity=Decimal("1"), unit_price=100000,
        )
        plain = Product.objects.create(
            code="plain-dish", name="Trà đá", category="drink", price=5000,
        )
        super_admin = User.objects.create_user(
            username="sync-super", password="pw123456", role="super_admin",
        )
        self.client.force_login(super_admin)
        response = self.post_json(
            reverse("branch_product_recipe_update", args=[plain.code]),
            {"recipes": [{"name": "Thịt", "qty": 2, "unit": "kg"}]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            BranchProductAvailability.objects.get(branch=self.branch, product=plain).status,
            BranchProductAvailability.Status.OUT_OF_STOCK,
        )
        self.assertEqual(
            BranchProductAvailability.objects.get(branch=self.branch2, product=plain).status,
            BranchProductAvailability.Status.LOW,
        )

    def test_product_list_available_branches_and_availability_map(self):
        self.ingredient.quantity = Decimal("10")
        self.ingredient.save(update_fields=["quantity"])
        # branch2 tạm ngưng nhận đơn → không được tính là còn phục vụ
        self.branch2.is_accepting_orders = False
        self.branch2.save(update_fields=["is_accepting_orders"])
        response = self.client.get(reverse("product_list"))
        self.assertEqual(response.status_code, 200)
        row = next(p for p in response.json()["products"] if p["code"] == self.product.code)
        self.assertEqual(row["total_branches"], 2)
        self.assertEqual(row["available_branches"], 1)
        self.assertEqual(
            row["availability"][str(self.branch.id)],
            BranchProductAvailability.Status.AVAILABLE,
        )
        self.assertEqual(
            row["availability"][str(self.branch2.id)],
            BranchProductAvailability.Status.OUT_OF_STOCK,
        )

        # branch2 mở lại nhưng quá tải → vẫn không phục vụ được
        self.branch2.is_accepting_orders = True
        self.branch2.max_capacity = 1
        self.branch2.save(update_fields=["is_accepting_orders", "max_capacity"])
        Order.objects.create(
            customer=self.customer, branch=self.branch2,
            status=Order.Status.CONFIRMED,
            recipient_name="Khách", recipient_phone="0912345678",
            delivery_address="Hà Nội", subtotal=0, delivery_fee=0, total=0,
        )
        row = next(
            p for p in self.client.get(reverse("product_list")).json()["products"]
            if p["code"] == self.product.code
        )
        self.assertEqual(row["available_branches"], 1)
        self.assertEqual(
            row["availability"][str(self.branch2.id)],
            BranchProductAvailability.Status.OUT_OF_STOCK,
        )

    def test_manual_availability_post_is_preserved(self):
        self.client.force_login(self.staff)
        url = reverse("branch_product_availability")
        response = self.post_json(url, {"product_code": self.product.code, "status": "off"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "off")
        self.assertEqual(
            self.get_availability().status, BranchProductAvailability.Status.OUT_OF_STOCK,
        )


class CheckoutAndCartRegressionTests(AuditBaseMixin, TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(
            name="Chi nhánh gần", address="Hà Nội",
            latitude=Decimal("21.034500"), longitude=Decimal("105.814200"),
            max_capacity=5,
        )
        self.customer = User.objects.create_user(
            username="checkout-customer", password="pw123456", role="customer",
        )
        self.product = Product.objects.create(
            code="checkout-dish", name="Cơm gà", category="com", price=50000,
        )

    def test_cart_and_checkout_block_product_off_everywhere(self):
        Availability = BranchProductAvailability
        Availability.objects.create(
            branch=self.branch, product=self.product,
            status=Availability.Status.OUT_OF_STOCK,
        )
        self.client.force_login(self.customer)
        add = self.post_json(reverse("cart_item", args=[self.product.code]), {"quantity": 1})
        self.assertEqual(add.status_code, 409)
        self.assertFalse(CartItem.objects.filter(product=self.product).exists())

        cart = Cart.objects.get(customer=self.customer)
        CartItem.objects.create(cart=cart, product=self.product, quantity=1)
        checkout = self.post_json(reverse("order_list_create"), VALID_ORDER_PAYLOAD)
        self.assertEqual(checkout.status_code, 409)
        self.assertIn("hết", checkout.json()["error"])
        self.assertEqual(Order.objects.count(), 0)
        self.assertTrue(CartItem.objects.filter(cart=cart, product=self.product).exists())

    def test_product_without_recipe_and_with_missing_stock_is_checked(self):
        Ingredient.objects.create(
            branch=self.branch, name="Thịt", unit="kg",
            quantity=Decimal("0"), min_quantity=Decimal("0"), unit_price=1000,
        )
        ProductIngredient.objects.create(
            product=self.product, ingredient_name="Thịt",
            quantity_per_portion=Decimal("1"), unit="kg",
        )
        self.client.force_login(self.customer)
        add = self.post_json(reverse("cart_item", args=[self.product.code]), {"quantity": 1})
        self.assertEqual(add.status_code, 409)

        # Không có nguyên liệu/công thức và không có row availability → coi như còn bán.
        plain = Product.objects.create(
            code="plain-ok", name="Trà đá", category="drink", price=5000,
        )
        add_ok = self.post_json(reverse("cart_item", args=[plain.code]), {"quantity": 1})
        self.assertEqual(add_ok.status_code, 200)

    def test_checkout_assigns_branch_and_writes_dispatch_log_in_transaction(self):
        self.client.force_login(self.customer)
        self.post_json(reverse("cart_item", args=[self.product.code]), {"quantity": 1})
        response = self.post_json(reverse("order_list_create"), VALID_ORDER_PAYLOAD)
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["dispatch_reason"], "ok")
        order = Order.objects.get(code=body["order"]["code"])
        self.assertEqual(order.branch, self.branch)
        self.assertEqual(body["order"]["branch_id"], self.branch.id)
        log = DispatchLog.objects.get(order=order)
        self.assertEqual(log.chosen_branch, self.branch)
        self.assertEqual(log.reason, "ok")

    def test_checkout_does_not_assign_branch_over_capacity(self):
        Order.objects.create(
            customer=self.customer, branch=self.branch, status=Order.Status.CONFIRMED,
            recipient_name="Khách cũ", recipient_phone="0912345678",
            delivery_address="Hà Nội", subtotal=0, delivery_fee=0, total=0,
        )
        self.branch.max_capacity = 1
        self.branch.save(update_fields=["max_capacity"])
        self.client.force_login(self.customer)
        self.post_json(reverse("cart_item", args=[self.product.code]), {"quantity": 1})
        response = self.post_json(reverse("order_list_create"), VALID_ORDER_PAYLOAD)
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["dispatch_reason"], "no_candidate")
        self.assertIsNone(body["order"]["branch_id"])
        order = Order.objects.get(code=body["order"]["code"])
        self.assertIsNone(order.branch)
        self.assertTrue(DispatchLog.objects.filter(order=order, reason="no_candidate").exists())


class CustomerCancelOrderRegressionTests(AuditBaseMixin, TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(
            name="Chi nhánh hủy", address="Hà Nội", max_capacity=1,
        )
        self.other_branch = Branch.objects.create(name="Chi nhánh khác", address="Hà Nội")
        self.customer = User.objects.create_user(
            username="cancel-customer", password="pw123456", role="customer",
        )
        self.other_customer = User.objects.create_user(
            username="cancel-other", password="pw123456", role="customer",
        )
        self.staff = User.objects.create_user(
            username="cancel-staff", password="pw123456", role="branch_staff",
        )
        BranchMembership.objects.create(user=self.staff, branch=self.branch)
        self.product = Product.objects.create(
            code="cancel-dish", name="Cơm gà", category="com", price=30000,
        )
        self.ingredient = Ingredient.objects.create(
            branch=self.branch, name="Thịt", unit="kg",
            quantity=Decimal("10"), min_quantity=Decimal("1"), unit_price=100000,
        )
        ProductIngredient.objects.create(
            product=self.product, ingredient_name="Thịt",
            quantity_per_portion=Decimal("2"), unit="kg",
        )

    def create_order(self, **kwargs):
        defaults = {
            "customer": self.customer,
            "payment_method": Order.PaymentMethod.CASH,
            "recipient_name": "Khách",
            "recipient_phone": "0912345678",
            "delivery_address": "Hà Nội",
            "subtotal": 30000,
            "delivery_fee": 15000,
            "total": 45000,
        }
        defaults.update(kwargs)
        return Order.objects.create(**defaults)

    def add_item(self, order, quantity=1):
        return OrderItem.objects.create(
            order=order, product=self.product, product_code=self.product.code,
            product_name=self.product.name, unit_price=self.product.price,
            quantity=quantity,
        )

    def cancel(self, order):
        return self.post_json(reverse("cancel_order", args=[order.code]))

    def test_cancel_confirmed_order_restocks_and_frees_capacity(self):
        order = self.create_order()
        self.add_item(order, quantity=2)
        self.client.force_login(self.staff)
        claimed = self.post_json(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(claimed.status_code, 200)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("6"))
        availability = BranchProductAvailability.objects.get(
            branch=self.branch, product=self.product,
        )
        self.assertEqual(availability.status, BranchProductAvailability.Status.AVAILABLE)

        self.client.force_login(self.customer)
        response = self.cancel(order)
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("10"))
        availability.refresh_from_db()
        self.assertEqual(availability.status, BranchProductAvailability.Status.AVAILABLE)

        # Công suất (max_capacity=1) đã được giải phóng cho đơn mới.
        second = self.create_order()
        self.add_item(second, quantity=1)
        self.client.force_login(self.staff)
        second_claim = self.post_json(reverse("claim_branch_order", args=[second.code]))
        self.assertEqual(second_claim.status_code, 200)

    def test_cancel_pending_qr_voids_transaction_and_blocks_payment(self):
        order = self.create_order(
            payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PENDING,
        )
        tx = PaymentTransaction.objects.create(
            order=order, invoice_number=f"{order.code}-P-TEST", amount=order.total,
            status=PaymentTransaction.Status.PENDING,
        )
        self.client.force_login(self.customer)
        response = self.cancel(order)
        self.assertEqual(response.status_code, 200)
        tx.refresh_from_db()
        self.assertEqual(tx.status, PaymentTransaction.Status.VOIDED)
        blocked = self.post_json(reverse("start_sepay_payment", args=[order.code]))
        self.assertEqual(blocked.status_code, 409)
        self.assertIn("hủy", blocked.json()["error"])

    def test_cancel_paid_qr_and_preparing_are_rejected(self):
        paid = self.create_order(
            payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PAID,
        )
        preparing = self.create_order(branch=self.branch, status=Order.Status.PREPARING)
        self.client.force_login(self.customer)
        self.assertEqual(self.cancel(paid).status_code, 409)
        self.assertEqual(self.cancel(preparing).status_code, 409)
        paid.refresh_from_db()
        preparing.refresh_from_db()
        self.assertEqual(paid.status, Order.Status.PENDING)
        self.assertEqual(preparing.status, Order.Status.PREPARING)

    def test_cancel_foreign_or_already_cancelled_order(self):
        order = self.create_order()
        self.client.force_login(self.other_customer)
        self.assertEqual(self.cancel(order).status_code, 404)
        self.client.force_login(self.customer)
        self.assertEqual(self.cancel(order).status_code, 200)
        repeat = self.cancel(order)
        self.assertEqual(repeat.status_code, 409)
        self.assertIn("đã được hủy", repeat.json()["error"])


class ShipperDeliveryLimitRegressionTests(AuditBaseMixin, TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Chi nhánh giao", address="Hà Nội")
        self.shipper = User.objects.create_user(
            username="limit-shipper", password="pw123456", role="delivery",
        )
        BranchMembership.objects.create(user=self.shipper, branch=self.branch)
        self.customer = User.objects.create_user(
            username="limit-customer", password="pw123456", role="customer",
        )

    def create_ready_order(self):
        return Order.objects.create(
            customer=self.customer, branch=self.branch, status=Order.Status.READY,
            payment_method=Order.PaymentMethod.CASH,
            recipient_name="Khách", recipient_phone="0912345678",
            delivery_address="Hà Nội", subtotal=30000, delivery_fee=15000, total=45000,
        )

    def test_shipper_is_capped_at_max_delivering_orders(self):
        orders = [self.create_ready_order() for _ in range(4)]
        self.client.force_login(self.shipper)
        for order in orders[:3]:
            response = self.post_json(reverse("claim_delivery_order", args=[order.code]))
            self.assertEqual(response.status_code, 200)
        blocked = self.post_json(reverse("claim_delivery_order", args=[orders[3].code]))
        self.assertEqual(blocked.status_code, 409)
        self.assertIn("tối đa", blocked.json()["error"])
        orders[3].refresh_from_db()
        self.assertIsNone(orders[3].shipper)
        self.assertEqual(orders[3].status, Order.Status.READY)

        # Hoàn tất 1 đơn thì được nhận tiếp.
        completed = self.post_json(
            reverse("update_branch_order_status", args=[orders[0].code]),
            {"status": Order.Status.COMPLETED},
        )
        self.assertEqual(completed.status_code, 200)
        again = self.post_json(reverse("claim_delivery_order", args=[orders[3].code]))
        self.assertEqual(again.status_code, 200)


class DineInAvailabilityRegressionTests(AuditBaseMixin, TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(
            name="Chi nhánh bàn", address="Hà Nội", max_capacity=2,
        )
        self.staff = User.objects.create_user(
            username="dine-staff", password="pw123456", role="branch_staff",
        )
        BranchMembership.objects.create(user=self.staff, branch=self.branch)
        self.table = Table.objects.create(branch=self.branch, name="B1")
        self.product = Product.objects.create(
            code="dine-dish", name="Cơm gà", category="com", price=30000,
        )
        self.ingredient = Ingredient.objects.create(
            branch=self.branch, name="Thịt", unit="kg",
            quantity=Decimal("10"), min_quantity=Decimal("1"), unit_price=100000,
        )
        ProductIngredient.objects.create(
            product=self.product, ingredient_name="Thịt",
            quantity_per_portion=Decimal("2"), unit="kg",
        )

    def public_post(self, payload):
        return self.post_json(reverse("public_create_dine_in_order"), payload)

    def dine_payload(self, quantity=1, note=""):
        return {
            "qr_code": str(self.table.qr_code),
            "note": note,
            "items": [{"product_code": self.product.code, "quantity": quantity}],
        }

    def test_table_info_exposes_branch_for_qr_filtering(self):
        self.branch.is_accepting_orders = False
        self.branch.save(update_fields=["is_accepting_orders"])
        info = self.client.get(reverse("public_table_info", args=[self.table.qr_code]))
        self.assertEqual(info.status_code, 200)
        body = info.json()
        self.assertEqual(body["branch_id"], self.branch.id)
        self.assertFalse(body["is_accepting_orders"])

    def test_public_order_rejected_when_branch_paused(self):
        self.branch.is_accepting_orders = False
        self.branch.save(update_fields=["is_accepting_orders"])
        response = self.public_post(self.dine_payload())
        self.assertEqual(response.status_code, 409)
        self.assertIn("tạm ngưng", response.json()["error"])
        self.assertEqual(DineInOrder.objects.count(), 0)

    def test_public_order_rejects_insufficient_ingredients(self):
        self.ingredient.quantity = Decimal("1")
        self.ingredient.save(update_fields=["quantity"])
        response = self.public_post(self.dine_payload())
        self.assertEqual(response.status_code, 400)
        self.assertIn("nguyên liệu", response.json()["error"])
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("1"))
        self.assertEqual(DineInOrder.objects.count(), 0)

        self.ingredient.quantity = Decimal("10")
        self.ingredient.save(update_fields=["quantity"])
        too_much = self.public_post(self.dine_payload(quantity=6))  # cần 12kg
        self.assertEqual(too_much.status_code, 400)
        self.assertIn("nguyên liệu", too_much.json()["error"])
        self.assertEqual(DineInOrder.objects.count(), 0)

    def test_public_order_rejects_when_branch_over_capacity(self):
        self.branch.max_capacity = 1
        self.branch.save(update_fields=["max_capacity"])
        existing = DineInOrder.objects.create(
            branch=self.branch, table=self.table, status=DineInOrder.Status.PENDING,
            total=30000,
        )
        response = self.public_post(self.dine_payload())
        self.assertEqual(response.status_code, 409)
        self.assertIn("đủ tải", response.json()["error"])
        self.assertEqual(DineInOrder.objects.count(), 1)

        existing.status = DineInOrder.Status.CANCELLED
        existing.save(update_fields=["status"])
        ok = self.public_post(self.dine_payload())
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()["ok"])

    def test_preparing_checks_stock_and_cancel_from_preparing_restocks(self):
        self.client.force_login(self.staff)
        order = DineInOrder.objects.create(
            branch=self.branch, table=self.table, status=DineInOrder.Status.PENDING,
            total=90000,
        )
        DineInOrderItem.objects.create(
            order=order, product=self.product, product_name=self.product.name,
            unit_price=30000, quantity=3, note="",  # cần 6kg
        )
        status_url = reverse("update_dine_in_order_status", args=[order.id])
        preparing = self.post_json(status_url, {"status": "preparing"})
        self.assertEqual(preparing.status_code, 200)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("4"))
        availability = BranchProductAvailability.objects.get(
            branch=self.branch, product=self.product,
        )
        self.assertEqual(availability.status, BranchProductAvailability.Status.AVAILABLE)

        cancelled = self.post_json(status_url, {"status": "cancelled"})
        self.assertEqual(cancelled.status_code, 200)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("10"))
        availability.refresh_from_db()
        self.assertEqual(availability.status, BranchProductAvailability.Status.AVAILABLE)
        self.table.refresh_from_db()
        self.assertEqual(self.table.status, Table.Status.EMPTY)

    def test_preparing_rejected_when_ingredients_run_out(self):
        self.client.force_login(self.staff)
        order = DineInOrder.objects.create(
            branch=self.branch, table=self.table, status=DineInOrder.Status.PENDING,
            total=90000,
        )
        DineInOrderItem.objects.create(
            order=order, product=self.product, product_name=self.product.name,
            unit_price=30000, quantity=3, note="",
        )
        self.ingredient.quantity = Decimal("2")
        self.ingredient.save(update_fields=["quantity"])
        status_url = reverse("update_dine_in_order_status", args=[order.id])
        blocked = self.post_json(status_url, {"status": "preparing"})
        self.assertEqual(blocked.status_code, 409)
        self.assertIn("nguyên liệu", blocked.json()["error"])
        order.refresh_from_db()
        self.assertEqual(order.status, DineInOrder.Status.PENDING)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("2"))


class NearbyBranchesRegressionTests(AuditBaseMixin, TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username="nearby-customer", password="pw123456", role="customer",
        )
        self.near_ok = Branch.objects.create(
            name="Gần đang mở", address="Hà Nội",
            latitude=Decimal("21.035000"), longitude=Decimal("105.805000"),
            max_capacity=5,
        )
        self.near_paused = Branch.objects.create(
            name="Gần tạm ngưng", address="Hà Nội",
            latitude=Decimal("21.040000"), longitude=Decimal("105.815000"),
            max_capacity=5, is_accepting_orders=False,
        )
        self.near_full = Branch.objects.create(
            name="Gần quá tải", address="Hà Nội",
            latitude=Decimal("21.045000"), longitude=Decimal("105.825000"),
            max_capacity=1,
        )
        self.far = Branch.objects.create(
            name="Xa", address="Hải Phòng",
            latitude=Decimal("20.865000"), longitude=Decimal("106.683000"),
            max_capacity=5,
        )
        self.inactive = Branch.objects.create(
            name="Đóng cửa", address="Hà Nội", is_active=False,
            latitude=Decimal("21.030000"), longitude=Decimal("105.800000"),
        )
        Order.objects.create(
            customer=self.customer, branch=self.near_full, status=Order.Status.CONFIRMED,
            recipient_name="Khách", recipient_phone="0912345678",
            delivery_address="Hà Nội", subtotal=0, delivery_fee=0, total=0,
        )

    def test_nearby_only_within_radius_and_reports_real_status(self):
        self.client.force_login(self.customer)
        response = self.client.get(
            reverse("customer_nearby_branches"), {"lat": 21.035, "lng": 105.805},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        rows = {row["id"]: row for row in body["branches"]}
        self.assertEqual(
            set(rows), {self.near_ok.id, self.near_paused.id, self.near_full.id},
        )
        self.assertNotIn(self.far.id, rows)
        self.assertNotIn(self.inactive.id, rows)
        self.assertEqual(body["branches"][0]["id"], self.near_ok.id)
        self.assertTrue(rows[self.near_ok.id]["in_service"])
        self.assertTrue(rows[self.near_ok.id]["within_radius"])
        self.assertFalse(rows[self.near_ok.id]["is_overloaded"])
        self.assertFalse(rows[self.near_paused.id]["in_service"])
        self.assertFalse(rows[self.near_paused.id]["is_accepting_orders"])
        self.assertTrue(rows[self.near_full.id]["is_overloaded"])
        self.assertFalse(rows[self.near_full.id]["in_service"])
        self.assertEqual(rows[self.near_full.id]["pct_load"], 100)
        self.assertEqual(body["max_distance_km"], 10.0)
