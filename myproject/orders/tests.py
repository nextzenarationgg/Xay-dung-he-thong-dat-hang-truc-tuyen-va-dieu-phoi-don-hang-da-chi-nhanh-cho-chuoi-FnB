import json
import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import BranchMembership, EmployeePayroll, EmployeeSalary
from branches.models import Branch, Ingredient, PurchaseLog
from .models import (
    Cart, CartItem, DispatchLog, Order, OrderItem,
    Product, ProductIngredient, BranchProductAvailability,
    Table, DineInOrder, DineInOrderItem, DineInPaymentTransaction,
    PaymentTransaction,
)

User = get_user_model()


class CustomerOrderingApiTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username="order-customer",
            password="test-password-123",
            role="customer",
        )
        self.other_customer = User.objects.create_user(
            username="other-customer",
            password="test-password-123",
            role="customer",
        )
        self.product = Product.objects.create(
            code="test-dish",
            name="Cơm thố xá xíu",
            category="com",
            price=59000,
        )
        self.client.force_login(self.customer)

    def post_json(self, url, data):
        return self.client.post(
            url,
            data=json.dumps(data),
            content_type="application/json",
        )

    def test_anonymous_customer_cannot_read_cart_or_orders(self):
        self.client.logout()

        cart_response = self.client.get(reverse("cart_detail"))
        order_response = self.client.get(reverse("order_list_create"))

        self.assertEqual(cart_response.status_code, 401)
        self.assertEqual(order_response.status_code, 401)

    def test_non_customer_user_cannot_mutate_cart(self):
        staff = User.objects.create_user(
            username="branch-staff",
            password="test-password-123",
            role="branch_staff",
        )
        self.client.force_login(staff)

        response = self.post_json(
            reverse("cart_item", args=[self.product.code]),
            {"quantity": 1},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Cart.objects.exists())

    def test_customer_can_add_update_and_remove_cart_items(self):
        url = reverse("cart_item", args=[self.product.code])

        add_response = self.post_json(url, {"quantity": 2, "price": 1, "note": "Ít rau"})
        self.assertEqual(add_response.status_code, 200)
        self.assertEqual(add_response.json()["subtotal"], 118000)
        self.assertEqual(add_response.json()["items"][0]["note"], "Ít rau")

        update_response = self.client.patch(
            url,
            data=json.dumps({"quantity": 3}),
            content_type="application/json",
        )
        self.assertEqual(update_response.json()["items"][0]["quantity"], 3)
        self.assertEqual(update_response.json()["subtotal"], 177000)

        remove_response = self.client.delete(url)
        self.assertEqual(remove_response.json()["items"], [])

    def test_cart_rejects_unknown_products_and_invalid_quantities(self):
        unknown_response = self.post_json(
            reverse("cart_item", args=["unknown"]),
            {"quantity": 1},
        )
        invalid_quantity_response = self.post_json(
            reverse("cart_item", args=[self.product.code]),
            {"quantity": 21},
        )

        self.assertEqual(unknown_response.status_code, 404)
        self.assertEqual(invalid_quantity_response.status_code, 400)
        self.assertFalse(CartItem.objects.exists())

    def test_cart_rejects_inactive_product_mutations_but_allows_delete(self):
        url = reverse("cart_item", args=[self.product.code])
        self.assertEqual(self.post_json(url, {"quantity": 1}).status_code, 200)

        self.product.is_active = False
        self.product.save(update_fields=["is_active"])

        self.assertEqual(self.post_json(url, {"quantity": 1}).status_code, 404)
        self.assertEqual(
            self.client.patch(
                url,
                data=json.dumps({"quantity": 2}),
                content_type="application/json",
            ).status_code,
            404,
        )
        delete_response = self.client.delete(url)
        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(delete_response.json()["items"], [])
        self.assertFalse(CartItem.objects.exists())

    def test_checkout_prunes_inactive_cart_items(self):
        inactive_product = Product.objects.create(
            code="inactive-dish",
            name="Món ngừng bán",
            category="com",
            price=30000,
            is_active=False,
        )
        cart = Cart.objects.create(customer=self.customer)
        CartItem.objects.create(cart=cart, product=self.product, quantity=2)
        CartItem.objects.create(cart=cart, product=inactive_product, quantity=1)
        payload = {
            "recipient_name": "Nguyễn Minh",
            "recipient_phone": "0912345678",
            "delivery_address": "12 Phố Huế, Hà Nội",
            "delivery_lat": 21.0280,
            "delivery_lng": 105.8540,
            "payment_method": "cod",
        }

        response = self.post_json(reverse("order_list_create"), payload)

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get(code=response.json()["order"]["code"])
        self.assertEqual(order.subtotal, 118000)
        self.assertEqual(order.total, 133000)
        self.assertEqual(
            list(order.items.values_list("product_code", "quantity")),
            [(self.product.code, 2)],
        )
        self.assertFalse(CartItem.objects.filter(cart=cart).exists())

        # Giỏ chỉ còn món ngừng bán: không tạo đơn và dọn sạch giỏ.
        CartItem.objects.create(cart=cart, product=inactive_product, quantity=1)
        empty_response = self.post_json(reverse("order_list_create"), payload)
        self.assertEqual(empty_response.status_code, 400)
        self.assertEqual(Order.objects.count(), 1)
        self.assertFalse(CartItem.objects.filter(cart=cart).exists())

    def test_checkout_rejects_unsupported_payment_method(self):
        cart = Cart.objects.create(customer=self.customer)
        CartItem.objects.create(cart=cart, product=self.product, quantity=1)

        response = self.post_json(
            reverse("order_list_create"),
            {
                "recipient_name": "Nguyễn Minh",
                "recipient_phone": "0912345678",
                "delivery_address": "12 Phố Huế, Hà Nội",
                "delivery_lat": 21.0280,
                "delivery_lng": 105.8540,
                "payment_method": "momo",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Order.objects.exists())
        self.assertTrue(cart.items.exists())

    def test_checkout_persists_order_snapshot_and_clears_cart(self):
        cart = Cart.objects.create(customer=self.customer)
        CartItem.objects.create(cart=cart, product=self.product, quantity=2, note="Không lấy hành")

        response = self.post_json(
            reverse("order_list_create"),
            {
                "recipient_name": "Nguyễn Minh",
                "recipient_phone": "0912345678",
                "delivery_address": "12 Phố Huế, Hà Nội",
                "delivery_lat": 21.0280,
                "delivery_lng": 105.8540,
                "payment_method": "cod",
                "note": "Gọi trước khi giao",
                "client_total": 1,
            },
        )

        self.assertEqual(response.status_code, 201)
        order_data = response.json()["order"]
        order = Order.objects.get(code=order_data["code"])
        item = OrderItem.objects.get(order=order)
        self.assertEqual(order.customer, self.customer)
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment_status, "pending")
        self.assertEqual(order.subtotal, 118000)
        self.assertEqual(order.delivery_fee, 15000)
        self.assertEqual(order.total, 133000)
        self.assertEqual(item.unit_price, self.product.price)
        self.assertEqual(item.quantity, 2)
        self.assertEqual(item.note, "Không lấy hành")
        self.assertFalse(cart.items.exists())

    def test_checkout_rejects_invalid_input_without_clearing_cart(self):
        cart = Cart.objects.create(customer=self.customer)
        CartItem.objects.create(cart=cart, product=self.product, quantity=1)

        response = self.post_json(
            reverse("order_list_create"),
            {
                "recipient_name": "Nguyễn Minh",
                "recipient_phone": "invalid",
                "delivery_address": "12 Phố Huế, Hà Nội",
                "delivery_lat": 21.0280,
                "delivery_lng": 105.8540,
                "payment_method": "cod",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Order.objects.exists())
        self.assertTrue(cart.items.exists())

    def test_customer_order_list_does_not_expose_another_customers_orders(self):
        order = Order.objects.create(
            customer=self.other_customer,
            payment_method=Order.PaymentMethod.CASH,
            recipient_name="Khách khác",
            recipient_phone="0912345678",
            delivery_address="Hà Nội",
            subtotal=59000,
            delivery_fee=15000,
            total=74000,
        )

        response = self.client.get(reverse("order_list_create"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["orders"], [])
        self.assertEqual(
            self.client.get(reverse("order_detail", args=[order.code])).status_code,
            404,
        )

    def test_customer_can_read_own_order_history_and_detail(self):
        order = Order.objects.create(
            customer=self.customer,
            payment_method=Order.PaymentMethod.CASH,
            recipient_name="Khách hàng",
            recipient_phone="0912345678",
            delivery_address="Hà Nội",
            subtotal=59000,
            delivery_fee=15000,
            total=74000,
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_code=self.product.code,
            product_name=self.product.name,
            unit_price=self.product.price,
            quantity=1,
        )

        list_response = self.client.get(reverse("order_list_create"))
        detail_response = self.client.get(reverse("order_detail", args=[order.code]))

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_response.json()["orders"][0]["code"], order.code)
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail_response.json()["order"]["items"][0]["product_code"], self.product.code)

    def test_product_catalog_is_readable_without_sign_in(self):
        self.client.logout()

        response = self.client.get(reverse("product_list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["products"][0]["code"], self.product.code)


class BranchOrderApiTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Miêu Quán Cầu Giấy", address="Hà Nội")
        self.other_branch = Branch.objects.create(name="Miêu Quán Ba Đình", address="Hà Nội")
        self.staff = User.objects.create_user(
            username="branch-order-staff",
            role="branch_staff",
        )
        BranchMembership.objects.create(user=self.staff, branch=self.branch)
        self.other_staff = User.objects.create_user(
            username="other-branch-staff",
            role="branch_staff",
        )
        BranchMembership.objects.create(user=self.other_staff, branch=self.other_branch)
        self.shipper = User.objects.create_user(
            username="branch-shipper",
            first_name="Nguyễn",
            last_name="Giao Hàng",
            phone="0912345678",
            role="delivery",
        )
        BranchMembership.objects.create(user=self.shipper, branch=self.branch)
        self.customer = User.objects.create_user(username="branch-order-customer", role="customer")

    def create_order(self, **kwargs):
        defaults = {
            "customer": self.customer,
            "payment_method": Order.PaymentMethod.CASH,
            "recipient_name": "Khách đặt món",
            "recipient_phone": "0912345678",
            "delivery_address": "12 Phố Huế, Hà Nội",
            "subtotal": 59000,
            "delivery_fee": 15000,
            "total": 74000,
        }
        defaults.update(kwargs)
        return Order.objects.create(**defaults)

    def test_branch_inbox_includes_unclaimed_and_own_orders_only(self):
        unclaimed = self.create_order()
        own_order = self.create_order(branch=self.branch)
        self.create_order(branch=self.other_branch)

        self.client.force_login(self.staff)
        response = self.client.get(reverse("branch_order_list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["branch"]["id"], self.branch.pk)
        self.assertEqual(
            {order["code"] for order in response.json()["orders"]},
            {unclaimed.code, own_order.code},
        )
        self.assertEqual(
            response.json()["shippers"],
            [
                {
                    "id": self.shipper.pk,
                    "name": "Nguyễn Giao Hàng",
                    "phone": "0912345678",
                    "active_orders": 0,
                }
            ],
        )

    def test_first_branch_to_claim_shared_order_owns_it(self):
        order = self.create_order()
        self.client.force_login(self.staff)

        response = self.client.post(reverse("claim_branch_order", args=[order.code]))

        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.branch, self.branch)
        self.assertEqual(order.accepted_by, self.staff)
        self.assertIsNotNone(order.accepted_at)
        self.assertEqual(order.status, Order.Status.CONFIRMED)

        self.client.force_login(self.other_staff)
        losing_claim = self.client.post(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(losing_claim.status_code, 409)
        self.assertNotIn(
            order.code,
            {item["code"] for item in self.client.get(reverse("branch_order_list")).json()["orders"]},
        )

    def test_branch_can_advance_only_its_order_through_preparation(self):
        order = self.create_order(branch=self.branch, status=Order.Status.CONFIRMED)
        self.client.force_login(self.staff)

        preparing = self.client.post(
            reverse("update_branch_order_status", args=[order.code]),
            data=json.dumps({"status": Order.Status.PREPARING}),
            content_type="application/json",
        )
        ready = self.client.post(
            reverse("update_branch_order_status", args=[order.code]),
            data=json.dumps({"status": Order.Status.READY}),
            content_type="application/json",
        )

        self.assertEqual(preparing.status_code, 200)
        self.assertEqual(ready.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)

        invalid_transition = self.client.post(
            reverse("update_branch_order_status", args=[order.code]),
            data=json.dumps({"status": "not-a-status"}),
            content_type="application/json",
        )
        self.assertEqual(invalid_transition.status_code, 400)

        skipped_transition = self.client.post(
            reverse("update_branch_order_status", args=[order.code]),
            data=json.dumps({"status": Order.Status.COMPLETED}),
            content_type="application/json",
        )
        # Nhân viên chi nhánh không được tự xác nhận hoàn tất thay shipper.
        self.assertEqual(skipped_transition.status_code, 403)

        self.client.force_login(self.other_staff)
        wrong_branch = self.client.post(
            reverse("update_branch_order_status", args=[order.code]),
            data=json.dumps({"status": Order.Status.PREPARING}),
            content_type="application/json",
        )
        self.assertEqual(wrong_branch.status_code, 409)

    def test_ready_order_is_claimed_by_delivery_from_its_branch(self):
        order = self.create_order(branch=self.branch, status=Order.Status.READY)
        self.client.force_login(self.shipper)

        before = self.client.get(reverse("branch_order_list")).json()["orders"]
        self.assertEqual({item["code"] for item in before}, {order.code})
        self.assertIsNone(before[0]["shipper_id"])

        response = self.client.post(
            reverse("claim_delivery_order", args=[order.code]),
        )

        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.shipper, self.shipper)
        self.assertEqual(order.status, Order.Status.DELIVERING)
        self.assertEqual(response.json()["order"]["shipper_name"], "Nguyễn Giao Hàng")
        persisted_order = next(
            item
            for item in self.client.get(reverse("branch_order_list")).json()["orders"]
            if item["code"] == order.code
        )
        self.assertEqual(persisted_order["status"], Order.Status.DELIVERING)
        self.assertEqual(persisted_order["shipper_id"], self.shipper.pk)

    def test_delivery_claim_rejects_staff_other_branch_and_duplicate(self):
        other_shipper = User.objects.create_user(
            username="other-branch-shipper", role="delivery",
        )
        BranchMembership.objects.create(user=other_shipper, branch=self.other_branch)
        same_branch_shipper = User.objects.create_user(
            username="same-branch-shipper", role="delivery",
        )
        BranchMembership.objects.create(user=same_branch_shipper, branch=self.branch)
        order = self.create_order(branch=self.branch, status=Order.Status.READY)
        claim_url = reverse("claim_delivery_order", args=[order.code])

        # Nhân viên/quản trị chi nhánh không được nhận thay shipper.
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(claim_url).status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)
        self.assertIsNone(order.shipper)

        # Shipper chi nhánh khác không thấy và không nhận được đơn.
        self.client.force_login(other_shipper)
        self.assertEqual(
            self.client.get(reverse("branch_order_list")).json()["orders"], [],
        )
        self.assertEqual(self.client.post(claim_url).status_code, 404)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.READY)
        self.assertIsNone(order.shipper)

        # Shipper đúng chi nhánh nhận được; shipper khác không nhận lại được.
        self.client.force_login(self.shipper)
        claimed = self.client.post(claim_url)
        duplicate = self.client.post(claim_url)
        self.assertEqual(claimed.status_code, 200)
        self.assertEqual(duplicate.status_code, 409)
        order.refresh_from_db()
        self.assertEqual(order.shipper, self.shipper)
        self.assertEqual(order.status, Order.Status.DELIVERING)

        self.client.force_login(same_branch_shipper)
        self.assertEqual(
            self.client.get(reverse("branch_order_list")).json()["orders"], [],
        )
        self.assertEqual(self.client.post(claim_url).status_code, 409)

    def test_assigned_order_is_completed_only_by_its_shipper(self):
        order = self.create_order(
            branch=self.branch,
            shipper=self.shipper,
            status=Order.Status.DELIVERING,
        )
        unassigned_order = self.create_order(
            branch=self.branch,
            status=Order.Status.DELIVERING,
        )
        other_shipper = User.objects.create_user(
            username="other-branch-shipper", role="delivery",
        )
        BranchMembership.objects.create(user=other_shipper, branch=self.branch)
        self.client.force_login(self.staff)

        staff_completion = self.client.post(
            reverse("update_branch_order_status", args=[order.code]),
            data=json.dumps({"status": Order.Status.COMPLETED}),
            content_type="application/json",
        )
        unassigned_completion = self.client.post(
            reverse("update_branch_order_status", args=[unassigned_order.code]),
            data=json.dumps({"status": Order.Status.COMPLETED}),
            content_type="application/json",
        )
        self.assertEqual(staff_completion.status_code, 403)
        self.assertEqual(unassigned_completion.status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DELIVERING)
        self.assertFalse(PaymentTransaction.objects.filter(order=order).exists())

        # Quản trị chi nhánh cũng không được xác nhận hoàn tất thay shipper.
        admin = User.objects.create_user(
            username="branch-order-admin", role="branch_admin",
        )
        BranchMembership.objects.create(user=admin, branch=self.branch)
        self.client.force_login(admin)
        admin_completion = self.client.post(
            reverse("update_branch_order_status", args=[order.code]),
            data=json.dumps({"status": Order.Status.COMPLETED}),
            content_type="application/json",
        )
        self.assertEqual(admin_completion.status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DELIVERING)
        self.assertFalse(PaymentTransaction.objects.filter(order=order).exists())

        # Sau khi đã giao shipper, nhân viên chi nhánh không được đổi trạng thái nữa.
        for backward_status in (Order.Status.PREPARING, Order.Status.READY):
            self.assertEqual(
                self.client.post(
                    reverse("update_branch_order_status", args=[order.code]),
                    data=json.dumps({"status": backward_status}),
                    content_type="application/json",
                ).status_code,
                409,
            )

        # Shipper khác không thấy và không hoàn tất được đơn này.
        self.client.force_login(other_shipper)
        self.assertEqual(
            [
                item["code"]
                for item in self.client.get(reverse("branch_order_list")).json()["orders"]
            ],
            [],
        )
        other_shipper_completion = self.client.post(
            reverse("update_branch_order_status", args=[order.code]),
            data=json.dumps({"status": Order.Status.COMPLETED}),
            content_type="application/json",
        )
        self.assertEqual(other_shipper_completion.status_code, 409)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DELIVERING)

        self.client.force_login(self.shipper)
        response = self.client.post(
            reverse("update_branch_order_status", args=[order.code]),
            data=json.dumps({"status": Order.Status.COMPLETED}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.COMPLETED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertTrue(
            PaymentTransaction.objects.filter(
                order=order, status=PaymentTransaction.Status.PAID,
            ).exists()
        )
        persisted_order = next(
            item
            for item in self.client.get(reverse("branch_order_list")).json()["orders"]
            if item["code"] == order.code
        )
        self.assertEqual(persisted_order["status"], Order.Status.COMPLETED)

        repeated = self.client.post(
            reverse("update_branch_order_status", args=[order.code]),
            data=json.dumps({"status": Order.Status.COMPLETED}),
            content_type="application/json",
        )
        self.assertEqual(repeated.status_code, 409)

    def test_branch_api_rejects_customers_and_membershipless_staff(self):
        self.client.force_login(self.customer)
        forbidden = self.client.get(reverse("branch_order_list"))
        self.assertEqual(forbidden.status_code, 403)

        unassigned_staff = User.objects.create_user(
            username="unassigned-branch-staff",
            role="branch_staff",
        )
        self.client.force_login(unassigned_staff)
        no_membership = self.client.get(reverse("branch_order_list"))
        self.assertEqual(no_membership.status_code, 403)

        self.client.logout()
        anonymous = self.client.get(reverse("branch_order_list"))
        self.assertEqual(anonymous.status_code, 401)


class DispatchIntegrationTests(TestCase):
    """
    Test điều phối tự động: khi tạo đơn có tọa độ, hệ thống tự chọn chi nhánh.

    Công thức: Score = 0.35D + 0.30L + 0.20R + 0.15A
    Bán kính: 10 km. Ngoài bán kính → branch=NULL, reason='no_candidate'.
    """

    def setUp(self):
        self.customer = User.objects.create_user(
            username="dispatch-customer",
            password="test-password-123",
            role="customer",
        )
        self.product = Product.objects.create(
            code="dispatch-dish",
            name="Món test điều phối",
            category="com",
            price=50000,
        )
        # Ba Đình: rating 4.5, capacity 15
        self.branch_badinh = Branch.objects.create(
            name="Ba Đình",
            address="Ba Đình, Hà Nội",
            is_active=True,
            latitude=Decimal("21.034500"),
            longitude=Decimal("105.814200"),
            max_capacity=15,
            is_accepting_orders=True,
            rating=Decimal("4.50"),
            rating_count=20,
        )
        # Cầu Giấy: rating 4.8, capacity 12 — cách Ba Đình ~1.6 km
        self.branch_caugiay = Branch.objects.create(
            name="Cầu Giấy",
            address="Cầu Giấy, Hà Nội",
            is_active=True,
            latitude=Decimal("21.031300"),
            longitude=Decimal("105.798800"),
            max_capacity=12,
            is_accepting_orders=True,
            rating=Decimal("4.80"),
            rating_count=35,
        )
        self.client.force_login(self.customer)

    def _prepare_cart(self):
        cart = Cart.objects.create(customer=self.customer)
        CartItem.objects.create(cart=cart, product=self.product, quantity=2)

    def _post_order(self, **overrides):
        payload = {
            "recipient_name": "Test Dispatch",
            "recipient_phone": "0901234567",
            "delivery_address": "Test, Hà Nội",
            "delivery_lat": 21.0350,
            "delivery_lng": 105.8150,
            "payment_method": "cod",
        }
        payload.update(overrides)
        return self.client.post(
            reverse("order_list_create"),
            data=json.dumps(payload),
            content_type="application/json",
        )

    def test_assigns_nearest_branch_within_radius(self):
        """Đơn @ Ba Đình → gán Ba Đình; DispatchLog có reason='ok', có score."""
        self._prepare_cart()
        response = self._post_order(delivery_lat=21.0350, delivery_lng=105.8150)

        self.assertEqual(response.status_code, 201, response.content.decode())
        order = Order.objects.get(code=response.json()["order"]["code"])
        self.assertEqual(order.branch, self.branch_badinh)
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertIsNotNone(order.delivery_lat)
        self.assertIsNotNone(order.delivery_lng)

        log = DispatchLog.objects.get(order=order)
        self.assertEqual(log.reason, "ok")
        self.assertEqual(log.chosen_branch, self.branch_badinh)
        self.assertGreater(float(log.score), 0)
        self.assertIsNotNone(log.distance_km)

    def test_assigns_closer_branch_when_two_in_radius(self):
        """Đơn @ Cầu Giấy → gán Cầu Giấy, không phải Ba Đình (dù Ba Đình cũng trong 10 km)."""
        self._prepare_cart()
        response = self._post_order(delivery_lat=21.0310, delivery_lng=105.7980)

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get(code=response.json()["order"]["code"])
        self.assertEqual(order.branch, self.branch_caugiay)

    def test_rejects_missing_coordinates(self):
        """Thiếu delivery_lat/lng → 400, không tạo đơn."""
        self._prepare_cart()
        payload = {
            "recipient_name": "Test",
            "recipient_phone": "0901234567",
            "delivery_address": "Test",
            "payment_method": "cod",
        }
        response = self.client.post(
            reverse("order_list_create"),
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("vị trí", response.json()["error"].lower())
        self.assertFalse(Order.objects.exists())

    def test_rejects_coordinates_outside_vietnam(self):
        """Tọa độ New York → 400."""
        self._prepare_cart()
        response = self._post_order(delivery_lat=40.7128, delivery_lng=-74.0060)
        self.assertEqual(response.status_code, 400)
        self.assertIn("phạm vi", response.json()["error"].lower())
        self.assertFalse(Order.objects.exists())

    def test_queues_when_no_branch_in_radius(self):
        """Đơn @ TP.HCM, cách Hà Nội >1000 km → tạo thành công nhưng branch=NULL."""
        self._prepare_cart()
        response = self._post_order(
            delivery_address="TP.HCM",
            delivery_lat=10.7769,
            delivery_lng=106.7009,
        )
        self.assertEqual(response.status_code, 201)
        order = Order.objects.get(code=response.json()["order"]["code"])
        self.assertIsNone(order.branch)

        log = DispatchLog.objects.get(order=order)
        self.assertEqual(log.reason, "no_candidate")
        self.assertIsNone(log.chosen_branch)

    def test_full_capacity_branch_is_skipped(self):
        """Ba Đình đầy tải (max_capacity=0) → đơn @ Ba Đình phải rơi về Cầu Giấy."""
        self.branch_badinh.max_capacity = 0
        self.branch_badinh.save()
        self._prepare_cart()
        response = self._post_order(delivery_lat=21.0350, delivery_lng=105.8150)

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get(code=response.json()["order"]["code"])
        # Cầu Giấy cách Ba Đình ~1.6 km, vẫn trong bán kính 10 km
        self.assertEqual(order.branch, self.branch_caugiay)

    def test_branch_accepting_orders_off_is_skipped(self):
        """Cầu Giấy tạm ngưng nhận đơn → đơn @ Cầu Giấy không được gán vào Cầu Giấy.

        Đây đúng là lỗi user báo: 'nếu cầu giấy kín chỗ hoặc đóng cửa ... vẫn phân vào cầu giấy'.
        """
        self.branch_caugiay.is_accepting_orders = False
        self.branch_caugiay.save()
        self._prepare_cart()
        response = self._post_order(delivery_lat=21.0310, delivery_lng=105.7980)

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get(code=response.json()["order"]["code"])
        self.assertEqual(order.branch, self.branch_badinh)

    def test_branch_full_of_active_orders_is_skipped(self):
        """Chi nhánh đầy đơn đang xử lý (load >= max_capacity) không được gán đơn mới.

        Tải được tính theo các trạng thái đang hoạt động (PENDING..DELIVERING),
        không tính đơn đã hoàn thành/đã hủy.
        """
        # Cầu Giấy nhận 2 đơn đang PENDING với max_capacity=2 → đầy
        self.branch_caugiay.max_capacity = 2
        self.branch_caugiay.save()
        Order.objects.create(
            customer=self.customer, payment_method=Order.PaymentMethod.CASH,
            recipient_name="A", recipient_phone="0901234567",
            delivery_address="A", subtotal=50000, delivery_fee=15000, total=65000,
            branch=self.branch_caugiay, status=Order.Status.PENDING,
        )
        Order.objects.create(
            customer=self.customer, payment_method=Order.PaymentMethod.CASH,
            recipient_name="B", recipient_phone="0901234567",
            delivery_address="B", subtotal=50000, delivery_fee=15000, total=65000,
            branch=self.branch_caugiay, status=Order.Status.PREPARING,
        )
        # Một đơn đã hoàn thành không tính vào tải
        Order.objects.create(
            customer=self.customer, payment_method=Order.PaymentMethod.CASH,
            recipient_name="C", recipient_phone="0901234567",
            delivery_address="C", subtotal=50000, delivery_fee=15000, total=65000,
            branch=self.branch_caugiay, status=Order.Status.COMPLETED,
        )
        self._prepare_cart()
        response = self._post_order(delivery_lat=21.0310, delivery_lng=105.7980)

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get(code=response.json()["order"]["code"])
        self.assertEqual(order.branch, self.branch_badinh)

    def test_branch_with_product_toggled_off_is_skipped(self):
        """Món bị tắt ('off') tại Cầu Giấy → đơn có món đó không được gán Cầu Giấy.

        Đây là phần 'bật tắt món ăn' mà user yêu cầu kiểm tra.
        """
        BranchProductAvailability.objects.create(
            branch=self.branch_caugiay, product=self.product,
            status=BranchProductAvailability.Status.OUT_OF_STOCK,
        )
        self._prepare_cart()
        response = self._post_order(delivery_lat=21.0310, delivery_lng=105.7980)

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get(code=response.json()["order"]["code"])
        self.assertEqual(order.branch, self.branch_badinh)
        # Cầu Giấy vẫn có món khác, nên đơn không rơi vào no_candidate
        self.assertEqual(response.json()["dispatch_reason"], "ok")

    def test_branch_without_ingredients_is_skipped(self):
        """Chi nhánh không đủ nguyên liệu cho món trong đơn → bị loại.

        Phải tạo công thức (ProductIngredient) để kiểm tra logic 'đủ nguyên liệu',
        nếu không hệ thống coi là 'chưa có dữ liệu công thức' và bỏ qua kiểm tra.
        """
        ProductIngredient.objects.create(
            product=self.product, ingredient_name="Gạo",
            quantity_per_portion=Decimal("200"), unit="g",
        )
        Ingredient.objects.create(
            branch=self.branch_badinh, name="Gạo", quantity=0,
            min_quantity=0, unit_price=10000,
        )
        # Cầu Giấy có nguyên liệu gạo → chỉ Ba Đình bị loại
        Ingredient.objects.create(
            branch=self.branch_caugiay, name="Gạo", quantity=5000,
            min_quantity=0, unit_price=10000,
        )
        self._prepare_cart()
        response = self._post_order(delivery_lat=21.0350, delivery_lng=105.8150)

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get(code=response.json()["order"]["code"])
        self.assertEqual(order.branch, self.branch_caugiay)

    def test_assigned_branch_can_claim_and_other_cannot(self):
        """Sau khi dispatch gán Ba Đình, chỉ staff Ba Đình claim được; staff Cầu Giấy 409."""
        self._prepare_cart()
        response = self._post_order(delivery_lat=21.0350, delivery_lng=105.8150)
        order = Order.objects.get(code=response.json()["order"]["code"])
        self.assertEqual(order.branch, self.branch_badinh)

        # Staff Ba Đình claim → OK
        staff_badinh = User.objects.create_user(
            username="dispatch-staff-badinh", role="branch_staff",
        )
        BranchMembership.objects.create(user=staff_badinh, branch=self.branch_badinh)
        self.client.force_login(staff_badinh)
        ok = self.client.post(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(ok.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CONFIRMED)

        # Staff Cầu Giấy claim đơn đã CONFIRMED → 409
        staff_caugiay = User.objects.create_user(
            username="dispatch-staff-caugiay", role="branch_staff",
        )
        BranchMembership.objects.create(user=staff_caugiay, branch=self.branch_caugiay)
        self.client.force_login(staff_caugiay)
        losing = self.client.post(reverse("claim_branch_order", args=[order.code]))
        self.assertEqual(losing.status_code, 409)


class BranchApiRegressionBase(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(
            name="Miêu Quán Cầu Giấy", address="Hà Nội", max_capacity=20,
        )
        self.other_branch = Branch.objects.create(
            name="Miêu Quán Ba Đình", address="Hà Nội", max_capacity=20,
        )
        self.admin = User.objects.create_user(
            username="b-admin", password="pw123456", role="branch_admin",
        )
        self.staff = User.objects.create_user(
            username="b-staff", password="pw123456", role="branch_staff",
        )
        self.shipper = User.objects.create_user(
            username="b-shipper", password="pw123456", role="delivery",
            phone="0912345678", first_name="Nguyễn", last_name="Giao Hàng",
        )
        self.other_shipper = User.objects.create_user(
            username="b-shipper-2", password="pw123456", role="delivery",
        )
        for user in (self.admin, self.staff, self.shipper, self.other_shipper):
            BranchMembership.objects.create(user=user, branch=self.branch)
        self.other_admin = User.objects.create_user(
            username="other-admin", password="pw123456", role="branch_admin",
        )
        self.other_staff = User.objects.create_user(
            username="other-staff", password="pw123456", role="branch_staff",
        )
        BranchMembership.objects.create(user=self.other_admin, branch=self.other_branch)
        BranchMembership.objects.create(user=self.other_staff, branch=self.other_branch)
        self.customer = User.objects.create_user(
            username="b-customer", password="pw123456", role="customer",
        )
        self.product = Product.objects.create(
            code="b-dish", name="Cơm gà", category="com", price=30000,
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
            "recipient_name": "Khách đặt món",
            "recipient_phone": "0912345678",
            "delivery_address": "12 Phố Huế, Hà Nội",
            "subtotal": 59000,
            "delivery_fee": 15000,
            "total": 74000,
        }
        defaults.update(kwargs)
        return Order.objects.create(**defaults)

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


class BranchDeliveryPermissionTests(BranchApiRegressionBase):
    def test_delivery_role_scope_and_permissions(self):
        own = self.create_order(
            branch=self.branch, shipper=self.shipper, status=Order.Status.DELIVERING,
        )
        other = self.create_order(
            branch=self.branch, shipper=self.other_shipper, status=Order.Status.DELIVERING,
        )
        ready = self.create_order(branch=self.branch, status=Order.Status.READY)
        self.create_order(branch=self.branch, status=Order.Status.PENDING)
        unpaid_qr = self.create_order(
            branch=self.branch, shipper=self.shipper, status=Order.Status.DELIVERING,
            payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PENDING,
        )

        self.client.force_login(self.shipper)
        listing = self.client.get(reverse("branch_order_list"))
        self.assertEqual(listing.status_code, 200)
        # Shipper thấy đơn của mình và các đơn Sẵn sàng giao chưa có ai nhận của chi nhánh.
        self.assertEqual(
            {o["code"] for o in listing.json()["orders"]}, {own.code, ready.code},
        )

        forbidden = [
            self.client.get(reverse("branch_members_list")),
            self.client.get(reverse("branch_members_stats")),
            self.client.get(reverse("branch_payroll_list")),
            self.client.get(reverse("branch_payroll_stats")),
            self.client.get(reverse("branch_payroll_export_csv")),
            self.post_json(
                reverse("branch_member_add"),
                {"username": "x-user", "role": "branch_staff"},
            ),
            self.client.delete(
                reverse("branch_member_remove", args=[self.other_shipper.id])
            ),
            self.patch_json(
                reverse("branch_member_change_role", args=[self.other_shipper.id]),
                {"role": "branch_staff"},
            ),
            self.post_json(
                reverse("branch_payroll_upsert"),
                {"staff_id": self.staff.id, "period": "2026-03"},
            ),
            self.patch_json(
                reverse("branch_payroll_change_status", args=[1]),
                {"status": "approved"},
            ),
            self.post_json(reverse("claim_branch_order", args=[ready.code])),
            self.patch_json(
                reverse("update_branch_accepting_orders"),
                {"is_accepting_orders": True},
            ),
            self.post_json(
                reverse("branch_product_availability"),
                {"product_code": self.product.code, "status": "off"},
            ),
            self.post_json(
                reverse("branch_inventory_save"),
                {"items": [{"id": self.ingredient.id, "action": "add", "qty": 5, "price": 1000}]},
            ),
        ]
        for response in forbidden:
            self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="x-user").exists())
        self.assertFalse(BranchProductAvailability.objects.filter(branch=self.branch).exists())
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("10"))
        ready.refresh_from_db()
        self.assertEqual(ready.status, Order.Status.READY)
        self.assertIsNone(ready.shipper)

        self.assertEqual(
            self.post_json(
                reverse("update_branch_order_status", args=[own.code]),
                {"status": Order.Status.PREPARING},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.post_json(
                reverse("update_branch_order_status", args=[other.code]),
                {"status": Order.Status.COMPLETED},
            ).status_code,
            409,
        )
        self.assertEqual(
            self.post_json(
                reverse("update_branch_order_status", args=[unpaid_qr.code]),
                {"status": Order.Status.COMPLETED},
            ).status_code,
            409,
        )
        self.assertFalse(PaymentTransaction.objects.filter(order=own).exists())

        complete = self.post_json(
            reverse("update_branch_order_status", args=[own.code]),
            {"status": Order.Status.COMPLETED},
        )
        self.assertEqual(complete.status_code, 200)
        own.refresh_from_db()
        self.assertEqual(own.status, Order.Status.COMPLETED)
        self.assertEqual(own.payment_status, Order.PaymentStatus.PAID)
        receipt = PaymentTransaction.objects.get(
            order=own, status=PaymentTransaction.Status.PAID,
        )
        self.assertEqual(receipt.amount, own.total)

        self.assertEqual(
            self.post_json(reverse("confirm_branch_cod_payment", args=[own.code])).status_code,
            403,
        )

        self.client.force_login(self.staff)
        staff_confirm = self.post_json(
            reverse("confirm_branch_cod_payment", args=[own.code]),
        )
        self.assertEqual(staff_confirm.status_code, 200)
        self.assertEqual(
            PaymentTransaction.objects.filter(
                order=own, status=PaymentTransaction.Status.PAID,
            ).count(),
            1,
        )
        other.refresh_from_db()
        self.assertEqual(other.status, Order.Status.DELIVERING)
        unpaid_qr.refresh_from_db()
        self.assertEqual(unpaid_qr.payment_status, Order.PaymentStatus.PENDING)


class BranchStaffOrderFlowTests(BranchApiRegressionBase):
    def test_claim_rules_inventory_deduction_and_list_visibility(self):
        unpaid_qr = self.create_order(
            payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PENDING,
        )
        paid_qr = self.create_order(
            payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PAID,
        )
        cod_order = self.create_order()
        OrderItem.objects.create(
            order=cod_order, product=self.product, product_code=self.product.code,
            product_name=self.product.name, unit_price=self.product.price, quantity=2,
        )
        availability = BranchProductAvailability.objects.create(
            branch=self.branch, product=self.product,
            status=BranchProductAvailability.Status.AVAILABLE,
        )
        other_branch_order = self.create_order(
            branch=self.other_branch, status=Order.Status.PENDING,
        )

        self.client.force_login(self.staff)

        unpaid_claim = self.post_json(
            reverse("claim_branch_order", args=[unpaid_qr.code]),
        )
        self.assertEqual(unpaid_claim.status_code, 409)
        unpaid_qr.refresh_from_db()
        self.assertIsNone(unpaid_qr.branch)
        self.assertEqual(unpaid_qr.status, Order.Status.PENDING)
        self.assertIsNone(unpaid_qr.accepted_by)

        self.assertEqual(
            self.post_json(
                reverse("claim_branch_order", args=[other_branch_order.code]),
            ).status_code,
            409,
        )
        self.assertEqual(
            self.post_json(
                reverse("claim_branch_order", args=["KHONG-TON-TAI"]),
            ).status_code,
            404,
        )

        paid_claim = self.post_json(
            reverse("claim_branch_order", args=[paid_qr.code]),
        )
        self.assertEqual(paid_claim.status_code, 200)
        paid_qr.refresh_from_db()
        self.assertEqual(paid_qr.branch, self.branch)
        self.assertEqual(paid_qr.status, Order.Status.CONFIRMED)
        self.assertEqual(paid_qr.accepted_by, self.staff)
        self.assertIsNotNone(paid_qr.accepted_at)

        cod_claim = self.post_json(
            reverse("claim_branch_order", args=[cod_order.code]),
        )
        self.assertEqual(cod_claim.status_code, 200)
        cod_order.refresh_from_db()
        self.assertEqual(cod_order.branch, self.branch)
        self.assertEqual(cod_order.status, Order.Status.CONFIRMED)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("6"))
        availability.refresh_from_db()
        self.assertEqual(availability.status, BranchProductAvailability.Status.AVAILABLE)
        self.assertEqual(
            self.post_json(
                reverse("claim_branch_order", args=[cod_order.code]),
            ).status_code,
            409,
        )

        listing = self.client.get(reverse("branch_order_list"))
        self.assertEqual(listing.status_code, 200)
        data = listing.json()
        self.assertEqual(
            {o["code"] for o in data["orders"]},
            {paid_qr.code, cod_order.code},
        )
        self.assertEqual(
            {s["id"] for s in data["shippers"]},
            {self.shipper.id, self.other_shipper.id},
        )
        shipper_row = next(
            s for s in data["shippers"] if s["id"] == self.shipper.id
        )
        self.assertEqual(shipper_row["name"], "Nguyễn Giao Hàng")
        self.assertEqual(shipper_row["phone"], "0912345678")
        self.assertEqual(shipper_row["active_orders"], 0)

    def test_claim_delivery_order_and_qr_payment_rules(self):
        ready_unpaid_qr = self.create_order(
            branch=self.branch, status=Order.Status.READY,
            payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PENDING,
        )
        ready_paid_qr = self.create_order(
            branch=self.branch, status=Order.Status.READY,
            payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PAID,
        )
        ready_cod = self.create_order(
            branch=self.branch, status=Order.Status.READY,
        )
        preparing = self.create_order(
            branch=self.branch, status=Order.Status.PREPARING,
        )
        claim_url = lambda order: reverse("claim_delivery_order", args=[order.code])

        # Nhân viên/quản trị chi nhánh không được nhận đơn thay shipper.
        self.client.force_login(self.staff)
        self.assertEqual(self.post_json(claim_url(ready_paid_qr)).status_code, 403)

        self.client.force_login(self.shipper)
        listed = self.client.get(reverse("branch_order_list")).json()["orders"]
        self.assertEqual(
            {item["code"] for item in listed},
            {ready_paid_qr.code, ready_cod.code},
        )

        # Đơn QR chưa thanh toán hoặc chưa sẵn sàng giao không thể nhận.
        unpaid_claim = self.post_json(claim_url(ready_unpaid_qr))
        self.assertEqual(unpaid_claim.status_code, 409)
        ready_unpaid_qr.refresh_from_db()
        self.assertIsNone(ready_unpaid_qr.shipper)
        self.assertEqual(ready_unpaid_qr.status, Order.Status.READY)
        self.assertEqual(self.post_json(claim_url(preparing)).status_code, 409)
        self.assertEqual(
            self.post_json(
                reverse("claim_delivery_order", args=["KHONG-TON-TAI"]),
            ).status_code,
            404,
        )

        claimed = self.post_json(claim_url(ready_paid_qr))
        self.assertEqual(claimed.status_code, 200)
        self.assertEqual(claimed.json()["order"]["shipper_id"], self.shipper.pk)
        ready_paid_qr.refresh_from_db()
        self.assertEqual(ready_paid_qr.shipper, self.shipper)
        self.assertEqual(ready_paid_qr.status, Order.Status.DELIVERING)
        self.assertEqual(self.post_json(claim_url(ready_paid_qr)).status_code, 409)

        # Đơn đã có shipper nhận thì nhân viên chi nhánh không đổi trạng thái/hoàn tất thay.
        self.client.force_login(self.staff)
        self.assertEqual(
            self.post_json(
                reverse("update_branch_order_status", args=[ready_paid_qr.code]),
                {"status": Order.Status.PREPARING},
            ).status_code,
            409,
        )
        staff_complete = self.post_json(
            reverse("update_branch_order_status", args=[ready_paid_qr.code]),
            {"status": Order.Status.COMPLETED},
        )
        self.assertEqual(staff_complete.status_code, 403)
        self.assertEqual(
            self.post_json(
                reverse("update_branch_order_status", args=[ready_paid_qr.code]),
                {"status": Order.Status.READY},
            ).status_code,
            409,
        )
        ready_paid_qr.refresh_from_db()
        self.assertEqual(ready_paid_qr.status, Order.Status.DELIVERING)
        self.assertFalse(
            PaymentTransaction.objects.filter(order=ready_paid_qr).exists()
        )

        # Shipper khác không thấy đơn đã bị nhận, chỉ thấy đơn sẵn sàng còn trống;
        # không nhận lại và không hoàn tất thay được.
        self.client.force_login(self.other_shipper)
        self.assertEqual(
            {
                item["code"]
                for item in self.client.get(reverse("branch_order_list")).json()["orders"]
            },
            {ready_cod.code},
        )
        self.assertEqual(self.post_json(claim_url(ready_paid_qr)).status_code, 409)
        other_shipper_complete = self.post_json(
            reverse("update_branch_order_status", args=[ready_paid_qr.code]),
            {"status": Order.Status.COMPLETED},
        )
        self.assertEqual(other_shipper_complete.status_code, 409)

        # Shipper đã nhận đơn xác nhận hoàn tất được.
        self.client.force_login(self.shipper)
        shipper_list = self.client.get(reverse("branch_order_list")).json()["orders"]
        self.assertIn(ready_paid_qr.code, {item["code"] for item in shipper_list})
        completed_qr = self.post_json(
            reverse("update_branch_order_status", args=[ready_paid_qr.code]),
            {"status": Order.Status.COMPLETED},
        )
        self.assertEqual(completed_qr.status_code, 200)
        ready_paid_qr.refresh_from_db()
        self.assertEqual(ready_paid_qr.status, Order.Status.COMPLETED)
        self.assertEqual(ready_paid_qr.payment_status, Order.PaymentStatus.PAID)

        # Đơn COD: shipper tự nhận rồi hoàn tất sẽ tự tạo phiếu thu PAID.
        cod_claim = self.post_json(claim_url(ready_cod))
        self.assertEqual(cod_claim.status_code, 200)
        cod_complete = self.post_json(
            reverse("update_branch_order_status", args=[ready_cod.code]),
            {"status": Order.Status.COMPLETED},
        )
        self.assertEqual(cod_complete.status_code, 200)
        ready_cod.refresh_from_db()
        self.assertEqual(ready_cod.status, Order.Status.COMPLETED)
        self.assertEqual(ready_cod.payment_status, Order.PaymentStatus.PAID)
        self.assertTrue(
            PaymentTransaction.objects.filter(
                order=ready_cod, status=PaymentTransaction.Status.PAID,
            ).exists()
        )

    def test_cod_confirmation_and_accepting_orders_rules(self):
        completed_cod = self.create_order(
            branch=self.branch, status=Order.Status.COMPLETED,
        )
        pending_cod = self.create_order(
            branch=self.branch, status=Order.Status.PENDING,
        )
        completed_qr = self.create_order(
            branch=self.branch, status=Order.Status.COMPLETED,
            payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PAID,
        )
        self.client.force_login(self.staff)

        cod_url = lambda order: reverse("confirm_branch_cod_payment", args=[order.code])
        self.assertEqual(self.post_json(cod_url(pending_cod)).status_code, 409)
        self.assertEqual(self.post_json(cod_url(completed_qr)).status_code, 400)

        first = self.post_json(cod_url(completed_cod))
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["order"]["payment_status"], Order.PaymentStatus.PAID)
        first_invoice = first.json()["invoice_number"]
        second = self.post_json(cod_url(completed_cod))
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["invoice_number"], first_invoice)
        completed_cod.refresh_from_db()
        self.assertEqual(completed_cod.payment_status, Order.PaymentStatus.PAID)
        self.assertEqual(
            PaymentTransaction.objects.filter(
                order=completed_cod, status=PaymentTransaction.Status.PAID,
            ).count(),
            1,
        )

        accepting_url = reverse("update_branch_accepting_orders")
        self.assertEqual(
            self.patch_json(accepting_url, {"is_accepting_orders": False}).status_code,
            403,
        )
        self.client.force_login(self.admin)
        self.assertEqual(
            self.patch_json(accepting_url, {"is_accepting_orders": "yes"}).status_code,
            400,
        )
        self.assertEqual(self.patch_json(accepting_url, {}).status_code, 400)
        ok = self.patch_json(accepting_url, {"is_accepting_orders": False})
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()["success"])
        self.branch.refresh_from_db()
        self.assertFalse(self.branch.is_accepting_orders)


class BranchPayrollApiTests(BranchApiRegressionBase):
    def setUp(self):
        super().setUp()
        EmployeeSalary.objects.create(
            branch_membership=self.admin.branch_membership,
            base_salary=Decimal("6000000"), allowance=Decimal("1000000"),
            deduction=Decimal("1000000"), notes="ADMIN",
        )
        EmployeeSalary.objects.create(
            branch_membership=self.staff.branch_membership,
            base_salary=Decimal("3000000"), allowance=Decimal("0"),
            deduction=Decimal("0"),
        )

    def test_payroll_permissions_and_period_validation(self):
        payroll_urls = [
            ("get", reverse("branch_payroll_list")),
            ("get", reverse("branch_payroll_stats")),
            ("get", reverse("branch_payroll_export_csv")),
        ]
        for user in (self.staff, self.shipper):
            self.client.force_login(user)
            for method, url in payroll_urls:
                self.assertEqual(getattr(self.client, method)(url).status_code, 403)
            self.assertEqual(
                self.post_json(
                    reverse("branch_payroll_upsert"),
                    {"staff_id": self.staff.id, "period": "2026-03"},
                ).status_code,
                403,
            )
            self.assertEqual(
                self.patch_json(
                    reverse("branch_payroll_change_status", args=[1]),
                    {"status": "approved"},
                ).status_code,
                403,
            )

        self.client.force_login(self.admin)
        list_url = reverse("branch_payroll_list")
        stats_url = reverse("branch_payroll_stats")
        export_url = reverse("branch_payroll_export_csv")
        for bad_period in ("2026-13", "2026-00", "abc", "1999-01"):
            self.assertEqual(
                self.client.get(list_url, {"period": bad_period}).status_code, 400,
            )
            self.assertEqual(
                self.client.get(stats_url, {"period": bad_period}).status_code, 400,
            )
            self.assertEqual(
                self.client.get(export_url, {"period": bad_period}).status_code, 400,
            )

        default_list = self.client.get(list_url)
        self.assertEqual(default_list.status_code, 200)
        self.assertEqual(
            default_list.json()["period"],
            timezone.localdate().strftime("%Y-%m"),
        )

        listing = self.client.get(list_url, {"period": "2026-03"})
        self.assertEqual(listing.status_code, 200)
        data = listing.json()
        self.assertEqual(data["period"], "2026-03")
        self.assertEqual(data["period_display"], "03/2026")
        rows = {row["username"]: row for row in data["payrolls"]}
        self.assertEqual(
            set(rows), {"b-admin", "b-staff", "b-shipper", "b-shipper-2"},
        )
        self.assertIsNone(rows["b-staff"]["id"])
        self.assertFalse(rows["b-staff"]["is_existing"])
        self.assertEqual(rows["b-staff"]["status"], EmployeePayroll.Status.PENDING)
        self.assertEqual(rows["b-staff"]["status_display"], "Chờ duyệt")
        self.assertEqual(rows["b-staff"]["base_salary"], "3000000")
        self.assertEqual(rows["b-staff"]["net_salary"], "3000000")
        self.assertEqual(rows["b-admin"]["base_salary"], "6000000")
        self.assertEqual(rows["b-admin"]["allowance"], "1000000")
        self.assertEqual(rows["b-admin"]["deduction"], "1000000")
        self.assertEqual(rows["b-admin"]["net_salary"], "6000000")
        # Thành viên chưa có cấu hình lương không được làm lỗi danh sách.
        self.assertEqual(rows["b-shipper"]["base_salary"], "0")
        self.assertEqual(rows["b-shipper"]["allowance"], "0")
        self.assertEqual(rows["b-shipper"]["deduction"], "0")
        self.assertEqual(rows["b-shipper"]["net_salary"], "0")
        self.assertEqual(rows["b-shipper"]["notes"], "")

        searched = self.client.get(list_url, {"period": "2026-03", "search": "b-staff"})
        self.assertEqual(
            [row["username"] for row in searched.json()["payrolls"]], ["b-staff"],
        )

        # Chi nhánh khác chỉ thấy nhân sự của mình và không thao tác chéo được.
        self.client.force_login(self.other_admin)
        other_list = self.client.get(list_url, {"period": "2026-03"})
        self.assertEqual(other_list.status_code, 200)
        self.assertEqual(
            {row["username"] for row in other_list.json()["payrolls"]},
            {"other-admin", "other-staff"},
        )
        self.assertEqual(
            self.post_json(
                reverse("branch_payroll_upsert"),
                {"staff_id": self.staff.id, "period": "2026-03", "base_salary": 1000},
            ).status_code,
            404,
        )
        other_created = self.post_json(
            reverse("branch_payroll_upsert"),
            {"staff_id": self.other_staff.id, "period": "2026-03", "base_salary": 1000},
        )
        self.assertEqual(other_created.status_code, 200)
        other_payroll_id = other_created.json()["payroll"]["id"]
        self.client.force_login(self.admin)
        self.assertEqual(
            self.patch_json(
                reverse("branch_payroll_change_status", args=[other_payroll_id]),
                {"status": "approved"},
            ).status_code,
            404,
        )

    def test_payroll_lifecycle_state_machine_and_stats(self):
        self.client.force_login(self.admin)
        upsert_url = reverse("branch_payroll_upsert")

        def upsert(payload):
            return self.post_json(upsert_url, payload)

        inactive_member = User.objects.create_user(
            username="b-inactive", role="branch_staff", is_active=False,
        )
        BranchMembership.objects.create(user=inactive_member, branch=self.branch)
        invalid_upserts = [
            ({"period": "2026-03"}, 400),
            ({"staff_id": "abc", "period": "2026-03"}, 400),
            ({"staff_id": True, "period": "2026-03"}, 400),
            ({"staff_id": 999999, "period": "2026-03"}, 404),
            ({"staff_id": self.other_staff.id, "period": "2026-03"}, 404),
            ({"staff_id": self.staff.id, "period": "2026-13"}, 400),
            ({"staff_id": self.staff.id}, 400),
            ({"staff_id": self.staff.id, "period": "2026-03", "base_salary": -1}, 400),
            ({"staff_id": self.staff.id, "period": "2026-03", "base_salary": "abc"}, 400),
            ({"staff_id": self.staff.id, "period": "2026-03", "base_salary": "100.5"}, 400),
            ({"staff_id": self.staff.id, "period": "2026-03", "base_salary": 1000000000000}, 400),
            ({"staff_id": self.staff.id, "period": "2026-03", "base_salary": 1000, "allowance": -5}, 400),
            (
                {
                    "staff_id": self.staff.id, "period": "2026-03",
                    "base_salary": 5000000, "allowance": 500000,
                    "deduction": 5500001,
                },
                400,
            ),
            ({"staff_id": self.staff.id, "period": "2026-03", "base_salary": 1000, "notes": "x" * 501}, 400),
            ({"staff_id": self.staff.id, "period": "2026-03", "base_salary": 1000, "notes": 123}, 400),
            ({"staff_id": inactive_member.id, "period": "2026-03", "base_salary": 1000}, 400),
        ]
        for payload, expected_status in invalid_upserts:
            self.assertEqual(
                upsert(payload).status_code, expected_status, payload,
            )
        self.assertFalse(
            EmployeePayroll.objects.filter(
                branch=self.branch, period_month="2026-03-01",
            ).exists()
        )

        created = upsert({
            "staff_id": self.staff.id, "period": "2026-03",
            "base_salary": 5000000, "allowance": 500000, "deduction": 100000,
            "notes": "  ghi chú gốc  ",
        })
        self.assertEqual(created.status_code, 200)
        body = created.json()
        self.assertTrue(body["ok"])
        self.assertTrue(body["created"])
        payroll = body["payroll"]
        payroll_id = payroll["id"]
        self.assertIsNotNone(payroll_id)
        self.assertEqual(payroll["staff_id"], self.staff.id)
        self.assertEqual(payroll["status"], EmployeePayroll.Status.PENDING)
        self.assertEqual(payroll["base_salary"], "5000000")
        self.assertEqual(payroll["allowance"], "500000")
        self.assertEqual(payroll["deduction"], "100000")
        self.assertEqual(payroll["net_salary"], "5400000")
        self.assertEqual(payroll["notes"], "ghi chú gốc")
        self.assertEqual(payroll["period"], "2026-03")
        self.assertEqual(payroll["period_display"], "03/2026")

        record = EmployeePayroll.objects.get(pk=payroll_id)
        self.assertEqual(record.status, EmployeePayroll.Status.PENDING)
        self.assertEqual(record.created_by, self.admin)
        self.assertEqual(record.net_salary, Decimal("5400000"))
        self.assertEqual(record.period_month.isoformat(), "2026-03-01")

        reupserted = upsert({
            "staff_id": self.staff.id, "period": "2026-03", "base_salary": 5200000,
        })
        self.assertEqual(reupserted.status_code, 200)
        reupserted_body = reupserted.json()
        self.assertFalse(reupserted_body["created"])
        self.assertEqual(reupserted_body["payroll"]["id"], payroll_id)
        self.assertEqual(reupserted_body["payroll"]["status"], "pending")
        self.assertEqual(reupserted_body["payroll"]["base_salary"], "5200000")
        self.assertEqual(reupserted_body["payroll"]["allowance"], "0")
        self.assertEqual(reupserted_body["payroll"]["deduction"], "0")
        self.assertEqual(reupserted_body["payroll"]["net_salary"], "5200000")
        # Upsert không gửi notes thì notes mặc định rỗng (khác change-status).
        self.assertEqual(reupserted_body["payroll"]["notes"], "")
        record.refresh_from_db()
        self.assertEqual(record.status, EmployeePayroll.Status.PENDING)
        self.assertEqual(record.created_by, self.admin)

        noted = upsert({
            "staff_id": self.staff.id, "period": "2026-03",
            "base_salary": 5200000, "notes": "lần 2",
        })
        self.assertEqual(noted.status_code, 200)
        self.assertEqual(noted.json()["payroll"]["notes"], "lần 2")

        stats = self.client.get(
            reverse("branch_payroll_stats"), {"period": "2026-03"},
        )
        self.assertEqual(stats.status_code, 200)
        stats_data = stats.json()
        self.assertEqual(stats_data["period"], "2026-03")
        self.assertEqual(stats_data["period_display"], "03/2026")
        self.assertEqual(stats_data["total_payroll_fund"], "5200000")
        self.assertEqual(stats_data["pending_amount"], "5200000")
        self.assertEqual(stats_data["paid_amount"], "0")
        self.assertEqual(stats_data["approved_amount"], "0")
        self.assertEqual(stats_data["rejected_amount"], "0")
        self.assertEqual(stats_data["pending_count"], 1)
        self.assertEqual(stats_data["total_staff_with_payroll"], 1)
        # 4 nhân viên active (admin, staff, shipper, shipper-2), 1 đã có bảng lương.
        self.assertEqual(stats_data["staff_without_payroll"], 3)
        self.assertEqual(stats_data["potential_total_fund"], "9000000")

        status_url = reverse("branch_payroll_change_status", args=[payroll_id])

        # pending -> paid (bỏ qua duyệt) bị chặn
        self.assertEqual(
            self.patch_json(status_url, {"status": "paid"}).status_code, 409,
        )
        self.assertEqual(
            self.patch_json(status_url, {"status": "bogus"}).status_code, 400,
        )
        self.assertEqual(
            self.patch_json(status_url, {"status": True}).status_code, 400,
        )
        self.assertEqual(
            self.patch_json(status_url, {"status": "approved", "notes": "x" * 501}).status_code,
            400,
        )
        record.refresh_from_db()
        self.assertEqual(record.status, EmployeePayroll.Status.PENDING)

        approved = self.patch_json(status_url, {"status": "approved"})
        self.assertEqual(approved.status_code, 200)
        approved_payload = approved.json()["payroll"]
        self.assertEqual(approved_payload["status"], "approved")
        self.assertEqual(approved_payload["notes"], "lần 2")
        record.refresh_from_db()
        self.assertEqual(record.approved_by, self.admin)
        self.assertIsNotNone(record.approved_at)
        self.assertIsNone(record.paid_by)
        self.assertIsNone(record.paid_at)

        approved_stats = self.client.get(
            reverse("branch_payroll_stats"), {"period": "2026-03"},
        ).json()
        self.assertEqual(approved_stats["pending_amount"], "0")
        self.assertEqual(approved_stats["approved_amount"], "5200000")
        self.assertEqual(approved_stats["approved_count"], 1)

        # Không thể sửa bản ghi đã duyệt / đã trả
        self.assertEqual(
            upsert({
                "staff_id": self.staff.id, "period": "2026-03", "base_salary": 1000,
            }).status_code,
            409,
        )
        record.refresh_from_db()
        self.assertEqual(record.base_salary, Decimal("5200000"))
        self.assertEqual(record.status, EmployeePayroll.Status.APPROVED)
        self.assertEqual(
            self.patch_json(status_url, {"status": "pending"}).status_code, 409,
        )

        rejected = self.patch_json(
            status_url, {"status": "rejected", "notes": "bị từ chối"},
        )
        self.assertEqual(rejected.status_code, 200)
        rejected_payload = rejected.json()["payroll"]
        self.assertEqual(rejected_payload["status"], "rejected")
        self.assertEqual(rejected_payload["notes"], "bị từ chối")
        record.refresh_from_db()
        self.assertIsNone(record.approved_by)
        self.assertIsNone(record.approved_at)
        self.assertIsNone(record.paid_by)
        self.assertIsNone(record.paid_at)
        self.assertEqual(
            self.patch_json(status_url, {"status": "approved"}).status_code, 409,
        )

        edited_rejected = upsert({
            "staff_id": self.staff.id, "period": "2026-03",
            "base_salary": 5000000, "notes": "sửa khi bị từ chối",
        })
        self.assertEqual(edited_rejected.status_code, 200)
        edited_payload = edited_rejected.json()["payroll"]
        self.assertFalse(edited_rejected.json()["created"])
        self.assertEqual(edited_payload["status"], "rejected")
        self.assertEqual(edited_payload["base_salary"], "5000000")
        self.assertEqual(edited_payload["notes"], "sửa khi bị từ chối")

        reopened = self.patch_json(status_url, {"status": "pending"})
        self.assertEqual(reopened.status_code, 200)
        self.assertEqual(reopened.json()["payroll"]["status"], "pending")
        # Không gửi notes thì giữ nguyên ghi chú cũ.
        self.assertEqual(
            reopened.json()["payroll"]["notes"], "sửa khi bị từ chối",
        )
        record.refresh_from_db()
        self.assertIsNone(record.approved_by)
        self.assertIsNone(record.paid_by)

        self.assertEqual(
            self.patch_json(status_url, {"status": "approved"}).status_code, 200,
        )
        paid = self.patch_json(status_url, {"status": "paid", "notes": "đã chi"})
        self.assertEqual(paid.status_code, 200)
        paid_payload = paid.json()["payroll"]
        self.assertEqual(paid_payload["status"], "paid")
        self.assertEqual(paid_payload["notes"], "đã chi")
        self.assertEqual(paid_payload["net_salary"], "5000000")
        record.refresh_from_db()
        self.assertEqual(record.approved_by, self.admin)
        self.assertIsNotNone(record.approved_at)
        self.assertEqual(record.paid_by, self.admin)
        self.assertIsNotNone(record.paid_at)

        for next_status in ("pending", "rejected", "approved"):
            self.assertEqual(
                self.patch_json(status_url, {"status": next_status}).status_code,
                409,
            )
        self.assertEqual(
            upsert({
                "staff_id": self.staff.id, "period": "2026-03", "base_salary": 999,
            }).status_code,
            409,
        )
        record.refresh_from_db()
        self.assertEqual(record.status, EmployeePayroll.Status.PAID)
        self.assertEqual(record.base_salary, Decimal("5000000"))

        paid_stats = self.client.get(
            reverse("branch_payroll_stats"), {"period": "2026-03"},
        ).json()
        self.assertEqual(paid_stats["total_payroll_fund"], "5000000")
        self.assertEqual(paid_stats["paid_amount"], "5000000")
        self.assertEqual(paid_stats["paid_count"], 1)
        self.assertEqual(paid_stats["pending_count"], 0)
        self.assertEqual(paid_stats["approved_count"], 0)
        self.assertEqual(paid_stats["rejected_count"], 0)

        self.assertEqual(
            self.patch_json(
                reverse("branch_payroll_change_status", args=[999999]),
                {"status": "approved"},
            ).status_code,
            404,
        )

    def test_payroll_export_csv(self):
        self.client.force_login(self.admin)
        created = self.post_json(
            reverse("branch_payroll_upsert"),
            {
                "staff_id": self.staff.id, "period": "2026-03",
                "base_salary": 5000000, "allowance": 500000,
                "deduction": 100000, "notes": "đã chốt",
            },
        )
        payroll_id = created.json()["payroll"]["id"]
        status_url = reverse("branch_payroll_change_status", args=[payroll_id])
        self.assertEqual(
            self.patch_json(status_url, {"status": "approved"}).status_code, 200,
        )
        self.assertEqual(
            self.patch_json(status_url, {"status": "paid"}).status_code, 200,
        )

        export_url = reverse("branch_payroll_export_csv")
        response = self.client.get(export_url, {"period": "2026-03"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/csv"))
        self.assertIn(
            f"payroll_branch{self.branch.pk}_202603.csv",
            response["Content-Disposition"],
        )
        text = response.content.decode("utf-8-sig")
        self.assertIn(
            "STT,Nhân viên,Vai trò,Lương cơ bản,Phụ cấp/Thưởng,Khấu trừ,Thực lĩnh,Trạng thái,Ghi chú",
            text,
        )
        self.assertIn("b-staff", text)
        self.assertIn("Đã thanh toán", text)
        self.assertIn("Chờ duyệt", text)
        self.assertIn("5,000,000", text)
        self.assertIn("5,400,000", text)
        self.assertIn("đã chốt", text)
        self.assertEqual(
            self.client.get(export_url, {"period": "2026-13"}).status_code, 400,
        )


class BranchMembersApiTests(BranchApiRegressionBase):
    def test_member_permissions_add_validation_and_stats(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("branch_members_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("branch_members_stats")).status_code, 403)
        self.assertEqual(
            self.post_json(
                reverse("branch_member_add"),
                {"username": "new-via-staff", "role": "branch_staff"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(
                reverse("branch_member_remove", args=[self.other_shipper.id])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.patch_json(
                reverse("branch_member_change_role", args=[self.other_shipper.id]),
                {"role": "branch_staff"},
            ).status_code,
            403,
        )
        self.assertFalse(User.objects.filter(username="new-via-staff").exists())
        self.client.force_login(self.shipper)
        self.assertEqual(self.client.get(reverse("branch_members_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("branch_members_stats")).status_code, 403)

        self.client.force_login(self.admin)
        add_url = reverse("branch_member_add")
        invalid_adds = [
            {},
            {"username": "ab", "role": "branch_staff"},
            {"username": "bad name!", "role": "branch_staff"},
            {"username": "newuser", "role": "super_admin"},
            {"username": "newuser", "role": "customer"},
            {"username": "newuser", "role": "branch_staff", "phone": "123"},
            {"username": "newuser", "role": "branch_staff", "email": "not-an-email"},
            {"username": "newuser", "role": "branch_staff", "password": "123"},
            {"username": "newuser", "role": "branch_staff", "password": 123456},
            {"username": "newuser", "role": "branch_staff", "full_name": "x" * 151},
            {"username": "newuser", "role": "branch_staff", "password": "x" * 129},
            {"username": "b-staff", "role": "branch_staff"},
            {"username": "newuser", "role": "branch_staff", "phone": "0912345678"},
        ]
        for payload in invalid_adds:
            self.assertEqual(
                self.post_json(add_url, payload).status_code, 400, payload,
            )
        self.assertFalse(
            User.objects.filter(username__in=["newuser", "ab", "bad name!"]).exists()
        )

        added = self.post_json(add_url, {
            "username": "newstaff", "role": "branch_staff",
            "full_name": "Nguyễn Văn Mới", "phone": "0901111222",
            "email": "new@example.com",
        })
        self.assertEqual(added.status_code, 200)
        body = added.json()
        self.assertTrue(body["ok"])
        self.assertTrue(body["generated_password"])
        self.assertNotIn("password", body)
        self.assertNotIn("password", body["member"])
        temp_password = body["temporary_password"]
        self.assertEqual(len(temp_password), 16)
        self.assertNotIn(temp_password, json.dumps(body["member"]))
        member = body["member"]
        self.assertEqual(member["username"], "newstaff")
        self.assertEqual(member["role"], "branch_staff")
        self.assertEqual(member["phone"], "0901111222")
        self.assertEqual(member["full_name"], "Nguyễn Văn Mới")
        self.assertEqual(member["email"], "new@example.com")
        self.assertTrue(member["is_active"])
        self.assertEqual(member["id"], User.objects.get(username="newstaff").id)

        new_user = User.objects.get(username="newstaff")
        self.assertEqual(new_user.first_name, "Nguyễn")
        self.assertEqual(new_user.last_name, "Văn Mới")
        self.assertEqual(new_user.phone, "0901111222")
        self.assertEqual(new_user.email, "new@example.com")
        self.assertEqual(new_user.role, "branch_staff")
        self.assertTrue(new_user.has_usable_password())
        self.assertTrue(new_user.check_password(temp_password))
        self.assertEqual(new_user.branch_membership.branch, self.branch)

        # Thành viên vừa tạo đăng nhập được ngay tại cổng nội bộ bằng mật khẩu tạm.
        login_client = Client()
        login_response = login_client.post(
            reverse("login"),
            {"username": "newstaff", "password": temp_password},
        )
        self.assertEqual(login_response.status_code, 302)
        self.assertEqual(login_response.url, reverse("branch_admin_dashboard"))
        self.assertEqual(
            login_client.get(reverse("branch_admin_dashboard")).status_code, 200,
        )

        explicit = self.post_json(add_url, {
            "username": "newadmin", "role": "branch_admin", "password": "Abcd1234!",
        })
        self.assertEqual(explicit.status_code, 200)
        explicit_body = explicit.json()
        self.assertFalse(explicit_body["generated_password"])
        self.assertNotIn("temporary_password", explicit_body)
        self.assertNotIn("password", explicit_body)
        new_admin = User.objects.get(username="newadmin")
        self.assertTrue(new_admin.check_password("Abcd1234!"))
        self.assertEqual(new_admin.role, "branch_admin")
        self.assertTrue(
            BranchMembership.objects.filter(user=new_admin, branch=self.branch).exists()
        )

        members = self.client.get(reverse("branch_members_list"))
        self.assertEqual(members.status_code, 200)
        rows = {row["username"]: row for row in members.json()["members"]}
        self.assertEqual(
            set(rows),
            {"b-admin", "b-staff", "b-shipper", "b-shipper-2", "newstaff", "newadmin"},
        )
        self.assertEqual(rows["newstaff"]["full_name"], "Nguyễn Văn Mới")
        self.assertEqual(rows["newadmin"]["role"], "branch_admin")
        self.assertEqual(
            set(rows["newstaff"]),
            {"id", "username", "role", "phone", "is_active", "full_name", "email", "date_joined"},
        )
        self.assertNotIn("password", json.dumps(members.json()))

        stats = self.client.get(reverse("branch_members_stats"))
        self.assertEqual(stats.status_code, 200)
        self.assertEqual(stats.json(), {
            "total": 6, "active": 6, "inactive": 0,
            "branch_admin": 2, "branch_staff": 2, "delivery": 2,
        })
        old_staff = User.objects.create_user(
            username="old-staff", role="branch_staff", is_active=False,
        )
        BranchMembership.objects.create(user=old_staff, branch=self.branch)
        stats2 = self.client.get(reverse("branch_members_stats")).json()
        self.assertEqual(stats2, {
            "total": 7, "active": 6, "inactive": 1,
            "branch_admin": 2, "branch_staff": 2, "delivery": 2,
        })

    def test_member_remove_and_change_role_guards(self):
        self.client.force_login(self.admin)
        remove_url = lambda uid: reverse("branch_member_remove", args=[uid])
        role_url = lambda uid: reverse("branch_member_change_role", args=[uid])

        self.assertEqual(
            self.delete_json(remove_url(self.admin.id)).status_code, 400,
        )
        self.assertEqual(
            self.patch_json(role_url(self.admin.id), {"role": "branch_staff"}).status_code,
            400,
        )
        self.assertEqual(
            self.patch_json(role_url(999999), {"role": "branch_staff"}).status_code,
            404,
        )
        self.assertEqual(
            self.patch_json(role_url(self.other_staff.id), {"role": "delivery"}).status_code,
            404,
        )
        self.assertEqual(
            self.patch_json(role_url(self.staff.id), {"role": "customer"}).status_code,
            400,
        )
        self.assertEqual(
            self.patch_json(role_url(self.staff.id), {"role": "invalid"}).status_code,
            400,
        )
        self.assertEqual(self.patch_json(role_url(self.staff.id), {}).status_code, 400)

        inactive_user = User.objects.create_user(
            username="mem-inactive", role="branch_staff", is_active=False,
        )
        BranchMembership.objects.create(user=inactive_user, branch=self.branch)
        self.assertEqual(
            self.patch_json(role_url(inactive_user.id), {"role": "delivery"}).status_code,
            400,
        )
        inactive_user.refresh_from_db()
        self.assertEqual(inactive_user.role, "branch_staff")

        changed = self.patch_json(role_url(self.staff.id), {"role": "delivery"})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json()["member"]["role"], "delivery")
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.role, "delivery")
        back = self.patch_json(role_url(self.staff.id), {"role": "branch_staff"})
        self.assertEqual(back.status_code, 200)
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.role, "branch_staff")
        same = self.patch_json(role_url(self.staff.id), {"role": "branch_staff"})
        self.assertEqual(same.status_code, 200)

        delivering = self.create_order(
            branch=self.branch, shipper=self.shipper, status=Order.Status.DELIVERING,
        )
        blocked = self.delete_json(remove_url(self.shipper.id))
        self.assertEqual(blocked.status_code, 409)
        self.assertTrue(BranchMembership.objects.filter(user=self.shipper).exists())
        self.shipper.refresh_from_db()
        self.assertTrue(self.shipper.is_active)

        removed = self.delete_json(remove_url(self.other_shipper.id))
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.json(), {"ok": True, "removed": self.other_shipper.id})
        self.assertFalse(BranchMembership.objects.filter(user=self.other_shipper).exists())
        self.other_shipper.refresh_from_db()
        self.assertFalse(self.other_shipper.is_active)

        removed_inactive = self.delete_json(remove_url(inactive_user.id))
        self.assertEqual(removed_inactive.status_code, 200)
        self.assertFalse(BranchMembership.objects.filter(user=inactive_user).exists())
        inactive_user.refresh_from_db()
        self.assertFalse(inactive_user.is_active)

        self.assertEqual(self.delete_json(remove_url(999999)).status_code, 404)
        self.assertEqual(
            self.delete_json(remove_url(self.other_admin.id)).status_code, 404,
        )

        delivering.status = Order.Status.COMPLETED
        delivering.save(update_fields=["status"])
        after_done = self.delete_json(remove_url(self.shipper.id))
        self.assertEqual(after_done.status_code, 200)
        self.assertFalse(BranchMembership.objects.filter(user=self.shipper).exists())
        self.shipper.refresh_from_db()
        self.assertFalse(self.shipper.is_active)


class DineInApiRegressionTests(BranchApiRegressionBase):
    def setUp(self):
        super().setUp()
        self.table = Table.objects.create(branch=self.branch, name="B1")
        self.product2 = Product.objects.create(
            code="b-drink", name="Trà đá", category="drink", price=5000,
        )
        self.inactive_product = Product.objects.create(
            code="b-off", name="Món tắt", category="com", price=20000, is_active=False,
        )
        self.out_of_stock_product = Product.objects.create(
            code="b-out", name="Món hết", category="com", price=20000,
        )
        BranchProductAvailability.objects.create(
            branch=self.branch, product=self.out_of_stock_product,
            status=BranchProductAvailability.Status.OUT_OF_STOCK,
        )

    def public_post(self, payload):
        return self.post_json(reverse("public_create_dine_in_order"), payload)

    def test_public_dine_in_order_validation_and_creation(self):
        qr = str(self.table.qr_code)
        base_item = [{"product_code": self.product.code, "quantity": 1}]
        invalid_cases = [
            ({}, 400),
            ({"qr_code": "", "items": base_item}, 400),
            ({"qr_code": 123, "items": base_item}, 400),
            ({"qr_code": qr}, 400),
            ({"qr_code": qr, "items": []}, 400),
            ({"qr_code": qr, "items": {"product_code": self.product.code, "quantity": 1}}, 400),
            ({"qr_code": qr, "items": "abc"}, 400),
            ({"qr_code": qr, "items": [1]}, 400),
            ({"qr_code": qr, "items": base_item * 51}, 400),
            ({"qr_code": qr, "items": [{"product_code": self.product.code, "quantity": "abc"}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": self.product.code, "quantity": -5}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": self.product.code, "quantity": 0}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": self.product.code, "quantity": 21}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": self.product.code, "quantity": 999999}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": self.product.code, "quantity": True}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": "", "quantity": 1}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": 123, "quantity": 1}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": self.inactive_product.code, "quantity": 1}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": "khong-co", "quantity": 1}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": self.out_of_stock_product.code, "quantity": 1}]}, 400),
            ({"qr_code": qr, "items": [{"product_code": self.product.code, "quantity": 1, "note": "x" * 501}]}, 400),
            ({"qr_code": qr, "items": base_item, "note": "x" * 501}, 400),
            ({"qr_code": "not-a-uuid", "items": base_item}, 404),
            ({"qr_code": str(uuid.uuid4()), "items": base_item}, 404),
        ]
        for payload, expected_status in invalid_cases:
            self.assertEqual(
                self.public_post(payload).status_code, expected_status, payload,
            )
        self.assertEqual(DineInOrder.objects.count(), 0)
        self.table.refresh_from_db()
        self.assertEqual(self.table.status, Table.Status.EMPTY)

        closed_branch = Branch.objects.create(
            name="Miêu Quán Đóng Cửa", address="Hà Nội", is_active=False,
        )
        closed_table = Table.objects.create(branch=closed_branch, name="B9")
        self.assertEqual(
            self.public_post({
                "qr_code": str(closed_table.qr_code), "items": base_item,
            }).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("public_table_info", args=[closed_table.qr_code])
            ).status_code,
            404,
        )
        self.assertEqual(DineInOrder.objects.count(), 0)

        valid = self.public_post({
            "qr_code": qr,
            "note": "Ít đá",
            "items": [
                {"product_code": self.product.code, "quantity": 2, "note": "không hành"},
                {"product_code": self.product2.code, "quantity": 1},
            ],
        })
        self.assertEqual(valid.status_code, 200)
        valid_body = valid.json()
        self.assertTrue(valid_body["ok"])
        order = DineInOrder.objects.get(pk=valid_body["order_id"])
        self.assertEqual(order.branch, self.branch)
        self.assertEqual(order.table, self.table)
        self.assertEqual(order.status, DineInOrder.Status.PENDING)
        self.assertEqual(order.payment_status, DineInOrder.PaymentStatus.PENDING)
        self.assertEqual(order.payment_method, "")
        self.assertEqual(order.total, 65000)
        self.assertEqual(order.note, "Ít đá")
        items = {item.product_id: item for item in order.items.all()}
        self.assertEqual(set(items), {self.product.code, self.product2.code})
        self.assertEqual(items[self.product.code].product_name, "Cơm gà")
        self.assertEqual(items[self.product.code].unit_price, 30000)
        self.assertEqual(items[self.product.code].quantity, 2)
        self.assertEqual(items[self.product.code].note, "không hành")
        self.assertEqual(items[self.product2.code].unit_price, 5000)
        self.assertEqual(items[self.product2.code].quantity, 1)
        self.assertEqual(items[self.product2.code].note, "")
        self.table.refresh_from_db()
        self.assertEqual(self.table.status, Table.Status.OCCUPIED)

        info = self.client.get(reverse("public_table_info", args=[self.table.qr_code]))
        self.assertEqual(info.status_code, 200)
        self.assertEqual(info.json()["table_name"], "B1")
        self.assertEqual(info.json()["branch_name"], self.branch.name)
        self.assertEqual(info.json()["status"], Table.Status.OCCUPIED)
        self.assertEqual(self.client.get("/api/public/table/not-a-uuid/").status_code, 404)
        self.assertEqual(
            self.client.get(
                reverse("public_table_info", args=[uuid.uuid4()])
            ).status_code,
            404,
        )

    def test_dine_in_status_flow_inventory_deduction_and_payment(self):
        self.client.force_login(self.staff)
        status_url = lambda order: reverse("update_dine_in_order_status", args=[order.id])
        order = DineInOrder.objects.create(
            branch=self.branch, table=self.table, status=DineInOrder.Status.PENDING,
            total=90000, note="",
        )
        DineInOrderItem.objects.create(
            order=order, product=self.product, product_name=self.product.name,
            unit_price=30000, quantity=3, note="",
        )

        self.assertEqual(
            self.post_json(status_url(order), {"status": "bogus"}).status_code, 400,
        )
        self.assertEqual(
            self.post_json(status_url(order), {"status": "completed"}).status_code, 400,
        )
        self.assertEqual(
            self.post_json(status_url(order), {"status": "served"}).status_code, 409,
        )
        self.assertEqual(
            self.post_json(status_url(order), {"status": "pending"}).status_code, 409,
        )
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("10"))
        order.refresh_from_db()
        self.assertEqual(order.status, DineInOrder.Status.PENDING)

        preparing = self.post_json(status_url(order), {"status": "preparing"})
        self.assertEqual(preparing.status_code, 200)
        self.assertEqual(preparing.json(), {"ok": True, "status": "preparing"})
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("4"))
        self.table.refresh_from_db()
        self.assertEqual(self.table.status, Table.Status.OCCUPIED)

        # Không lùi trạng thái và không trừ kho lặp lại.
        self.assertEqual(
            self.post_json(status_url(order), {"status": "pending"}).status_code, 409,
        )
        self.assertEqual(
            self.post_json(status_url(order), {"status": "preparing"}).status_code, 409,
        )
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("4"))

        served = self.post_json(status_url(order), {"status": "served"})
        self.assertEqual(served.status_code, 200)
        self.assertEqual(
            self.post_json(status_url(order), {"status": "preparing"}).status_code, 409,
        )
        self.assertEqual(
            self.post_json(status_url(order), {"status": "served"}).status_code, 409,
        )
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("4"))

        cancelled = self.post_json(status_url(order), {"status": "cancelled"})
        self.assertEqual(cancelled.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, DineInOrder.Status.CANCELLED)
        self.table.refresh_from_db()
        self.assertEqual(self.table.status, Table.Status.EMPTY)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("4"))

        # Không cho hủy đơn đã thanh toán.
        paid_order = DineInOrder.objects.create(
            branch=self.branch, table=self.table, status=DineInOrder.Status.PENDING,
            payment_status=DineInOrder.PaymentStatus.PAID,
            payment_method=DineInOrder.PaymentMethod.CASH, total=10000,
        )
        self.assertEqual(
            self.post_json(status_url(paid_order), {"status": "cancelled"}).status_code,
            409,
        )
        paid_order.refresh_from_db()
        self.assertEqual(paid_order.status, DineInOrder.Status.PENDING)

        # Không cho hủy đơn đang nằm trong giao dịch QR chờ xác nhận.
        qr_order = DineInOrder.objects.create(
            branch=self.branch, table=self.table, status=DineInOrder.Status.PENDING,
            total=30000,
        )
        pending_tx = DineInPaymentTransaction.objects.create(
            table=self.table, invoice_number="DIN-PENDING-1", amount=30000,
            status=DineInPaymentTransaction.Status.PENDING,
        )
        pending_tx.orders.add(qr_order)
        self.assertEqual(
            self.post_json(status_url(qr_order), {"status": "cancelled"}).status_code,
            409,
        )
        qr_order.refresh_from_db()
        self.assertEqual(qr_order.status, DineInOrder.Status.PENDING)
        pending_tx.status = DineInPaymentTransaction.Status.PAID
        pending_tx.save(update_fields=["status"])
        qr_order.payment_status = DineInOrder.PaymentStatus.PAID
        qr_order.save(update_fields=["payment_status"])
        self.assertEqual(
            self.post_json(status_url(qr_order), {"status": "cancelled"}).status_code,
            409,
        )

        self.client.force_login(self.other_staff)
        self.assertEqual(
            self.post_json(status_url(qr_order), {"status": "preparing"}).status_code,
            404,
        )

        # Thanh toán tiền mặt tại bàn: hoàn thành đơn và giải phóng bàn.
        self.client.force_login(self.staff)
        pay_table = Table.objects.create(branch=self.branch, name="B2")
        pay_order = DineInOrder.objects.create(
            branch=self.branch, table=pay_table, status=DineInOrder.Status.PENDING,
            total=50000, note="",
        )
        pay_url = reverse("branch_table_payment", args=[pay_table.id])
        self.assertEqual(
            self.post_json(pay_url, {"payment_method": "bogus"}).status_code, 400,
        )
        paid = self.post_json(pay_url, {"payment_method": "cash"})
        self.assertEqual(paid.status_code, 200)
        self.assertTrue(paid.json()["ok"])
        self.assertEqual(paid.json()["payment_status"], "paid")
        pay_order.refresh_from_db()
        self.assertEqual(pay_order.status, DineInOrder.Status.COMPLETED)
        self.assertEqual(pay_order.payment_status, DineInOrder.PaymentStatus.PAID)
        self.assertEqual(pay_order.payment_method, DineInOrder.PaymentMethod.CASH)
        pay_table.refresh_from_db()
        self.assertEqual(pay_table.status, Table.Status.EMPTY)
        tx = DineInPaymentTransaction.objects.get(
            table=pay_table, status=DineInPaymentTransaction.Status.PAID,
        )
        self.assertEqual(tx.amount, 50000)
        self.assertIn(pay_order, tx.orders.all())
        self.assertEqual(
            self.post_json(status_url(pay_order), {"status": "cancelled"}).status_code,
            409,
        )
        self.assertEqual(
            self.post_json(pay_url, {"payment_method": "cash"}).status_code, 409,
        )

        empty_table = Table.objects.create(branch=self.branch, name="B3")
        self.assertEqual(
            self.post_json(
                reverse("branch_table_payment", args=[empty_table.id]),
                {"payment_method": "cash"},
            ).status_code,
            409,
        )


class BranchInventoryAndTableTests(BranchApiRegressionBase):
    def test_ingredient_and_inventory_validation(self):
        self.client.force_login(self.staff)
        list_url = reverse("branch_ingredient_list")
        listing = self.client.get(list_url)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(
            [item["name"] for item in listing.json()["ingredients"]], ["Thịt"],
        )

        invalid_ingredients = [
            {},
            {"name": "Muối", "unit": ""},
            {"name": "x" * 151, "unit": "g"},
            {"name": "Muối", "unit": "u" * 21},
            {"name": "thịt", "unit": "kg"},
            {"name": "Muối", "unit": "g", "min_quantity": -1},
            {"name": "Muối", "unit": "g", "min_quantity": "abc"},
            {"name": "Muối", "unit": "g", "unit_price": -5},
            {"name": "Muối", "unit": "g", "unit_price": "1.5"},
        ]
        for payload in invalid_ingredients:
            self.assertEqual(
                self.post_json(list_url, payload).status_code, 400, payload,
            )
        self.assertFalse(
            Ingredient.objects.filter(branch=self.branch, name__iexact="Muối").exists()
        )

        created = self.post_json(list_url, {
            "name": "Muối", "unit": "g", "min_quantity": 2, "unit_price": 5000,
        })
        self.assertEqual(created.status_code, 201)
        salt_id = created.json()["id"]
        self.assertEqual(created.json()["name"], "Muối")
        self.assertEqual(created.json()["min_quantity"], 2.0)
        self.assertEqual(created.json()["unit_price"], 5000.0)
        self.assertEqual(created.json()["quantity"], 0.0)

        detail_url = reverse("branch_ingredient_detail", args=[salt_id])
        invalid_updates = [
            {"quantity": -1},
            {"quantity": "abc"},
            {"min_quantity": -1},
            {"min_quantity": "abc"},
            {"unit_price": "abc"},
            {"unit_price": -100},
            {"unit_price": 1.5},
            {"name": ""},
            {"name": "x" * 151},
            {"name": "THỊT"},
            {"unit": "u" * 21},
            {"unit": ""},
        ]
        for payload in invalid_updates:
            self.assertEqual(
                self.patch_json(detail_url, payload).status_code, 400, payload,
            )
        salt = Ingredient.objects.get(pk=salt_id)
        self.assertEqual(salt.name, "Muối")
        self.assertEqual(salt.unit, "g")
        self.assertEqual(salt.quantity, Decimal("0"))

        updated = self.patch_json(detail_url, {
            "quantity": 5.5, "min_quantity": 1, "unit_price": 7000,
            "name": "Muối tinh", "unit": "kg",
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["name"], "Muối tinh")
        self.assertEqual(updated.json()["unit"], "kg")
        self.assertEqual(updated.json()["quantity"], 5.5)
        self.assertEqual(updated.json()["min_quantity"], 1.0)
        self.assertEqual(updated.json()["unit_price"], 7000.0)

        other_ingredient = Ingredient.objects.create(
            branch=self.other_branch, name="Đường", unit="kg",
            quantity=Decimal("1"), min_quantity=Decimal("0"), unit_price=9000,
        )
        other_url = reverse("branch_ingredient_detail", args=[other_ingredient.id])
        self.assertEqual(self.patch_json(other_url, {"quantity": 2}).status_code, 404)
        self.assertEqual(self.client.delete(other_url).status_code, 404)
        self.assertEqual(self.client.delete(detail_url).status_code, 200)
        self.assertFalse(Ingredient.objects.filter(pk=salt_id).exists())

        save_url = reverse("branch_inventory_save")
        ing_id = self.ingredient.id
        invalid_inventory = [
            {},
            {"items": []},
            {"items": "abc"},
            {"items": [1]},
            {"items": [{"id": None, "action": "add", "qty": 1}]},
            {"items": [{"id": True, "action": "add", "qty": 1}]},
            {"items": [{"id": "abc", "action": "add", "qty": 1}]},
            {"items": [{"id": 999999, "action": "add", "qty": 1}]},
            {"items": [{"id": ing_id, "action": "khac", "qty": 1}]},
            {"items": [{"id": ing_id, "action": "add", "qty": 0}]},
            {"items": [{"id": ing_id, "action": "add", "qty": -5}]},
            {"items": [{"id": ing_id, "action": "add", "qty": "abc"}]},
            {"items": [{"id": ing_id, "action": "add", "qty": 1, "price": -1}]},
            {"items": [{"id": ing_id, "action": "add", "qty": 1, "price": "abc"}]},
            {"items": [{"id": ing_id, "action": "add", "qty": 1}, {"id": ing_id, "action": "add", "qty": 2}]},
            {"items": [{"id": ing_id, "action": "add", "qty": 1}], "note": "x" * 501},
        ]
        for payload in invalid_inventory:
            self.assertEqual(
                self.post_json(save_url, payload).status_code, 400, payload,
            )
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("10"))
        self.assertEqual(self.ingredient.unit_price, Decimal("100000"))
        self.assertFalse(PurchaseLog.objects.filter(branch=self.branch).exists())

        added = self.post_json(save_url, {
            "note": "Nhập thịt",
            "items": [{"id": ing_id, "action": "add", "qty": 5, "price": 120000}],
        })
        self.assertEqual(added.status_code, 200)
        self.assertTrue(added.json()["ok"])
        self.assertTrue(added.json()["code"].startswith("NH-"))
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("15"))
        self.assertEqual(self.ingredient.unit_price, Decimal("120000"))
        log = PurchaseLog.objects.get(branch=self.branch)
        self.assertEqual(log.note, "Nhập thịt")
        self.assertEqual(log.total_amount, Decimal("600000"))
        self.assertEqual(log.details[0]["action"], "add")
        self.assertEqual(log.details[0]["new_qty"], 15.0)

        subtracted = self.post_json(save_url, {
            "items": [{"id": ing_id, "action": "sub", "qty": 99}],
        })
        self.assertEqual(subtracted.status_code, 200)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity, Decimal("0"))
        self.assertEqual(self.ingredient.unit_price, Decimal("120000"))
        self.assertEqual(PurchaseLog.objects.filter(branch=self.branch).count(), 2)

    def test_table_validation_and_delete_guards(self):
        self.client.force_login(self.staff)
        tables_url = reverse("branch_table_list")
        self.assertEqual(self.client.get(tables_url).status_code, 200)
        self.assertEqual(self.client.get(tables_url).json()["tables"], [])
        self.assertEqual(self.post_json(tables_url, {}).status_code, 400)
        self.assertEqual(self.post_json(tables_url, {"name": "x" * 51}).status_code, 400)

        table1 = self.post_json(tables_url, {"name": "Bàn 1"})
        self.assertEqual(table1.status_code, 201)
        table1_id = table1.json()["id"]
        self.assertEqual(table1.json()["name"], "Bàn 1")
        self.assertEqual(table1.json()["status"], Table.Status.EMPTY)
        self.assertEqual(self.post_json(tables_url, {"name": "Bàn 1"}).status_code, 400)
        table2 = self.post_json(tables_url, {"name": "Bàn 2"})
        self.assertEqual(table2.status_code, 201)
        table2_id = table2.json()["id"]

        detail1 = reverse("branch_table_detail", args=[table1_id])
        for payload in (
            {"status": "bogus"},
            {"name": ""},
            {"name": "x" * 51},
            {"name": "Bàn 2"},
        ):
            self.assertEqual(
                self.patch_json(detail1, payload).status_code, 400, payload,
            )
        other_table = Table.objects.create(branch=self.other_branch, name="Bàn khác")
        self.assertEqual(
            self.patch_json(
                reverse("branch_table_detail", args=[other_table.id]),
                {"status": "occupied"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(
                reverse("branch_table_detail", args=[other_table.id])
            ).status_code,
            404,
        )

        updated = self.patch_json(detail1, {"name": "Bàn 1A", "status": "occupied"})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["name"], "Bàn 1A")
        self.assertEqual(updated.json()["status"], Table.Status.OCCUPIED)
        self.assertEqual(self.client.delete(detail1).status_code, 409)
        self.assertEqual(
            self.patch_json(detail1, {"status": "empty"}).status_code, 200,
        )
        self.assertEqual(self.client.delete(detail1).status_code, 200)
        self.assertFalse(Table.objects.filter(pk=table1_id).exists())

        # Bàn đã có đơn (kể cả đơn đã hủy) không được xóa.
        DineInOrder.objects.create(
            branch=self.branch, table_id=table2_id,
            status=DineInOrder.Status.CANCELLED, total=0,
        )
        detail2 = reverse("branch_table_detail", args=[table2_id])
        self.assertEqual(self.client.delete(detail2).status_code, 409)
        self.assertTrue(Table.objects.filter(pk=table2_id).exists())


class AdminDashboardApiTests(TestCase):
    def setUp(self):
        self.super_admin = User.objects.create_user(
            username="root-admin", password="pw123456", role="super_admin",
        )
        self.customer = User.objects.create_user(
            username="dash-customer", password="pw123456", role="customer",
        )
        self.branch = Branch.objects.create(
            name="Miêu Quán Cầu Giấy", address="Hà Nội",
            max_capacity=10, is_active=True, is_accepting_orders=True,
        )
        self.branch2 = Branch.objects.create(
            name="Miêu Quán Ba Đình", address="Hà Nội",
            max_capacity=20, is_active=True, is_accepting_orders=True,
        )
        self.admin = User.objects.create_user(
            username="dash-admin", password="pw123456", role="branch_admin",
        )
        self.staff = User.objects.create_user(
            username="dash-staff", password="pw123456", role="branch_staff",
        )
        self.inactive_staff = User.objects.create_user(
            username="dash-old", password="pw123456", role="branch_staff",
            is_active=False,
        )
        self.branch2_member = User.objects.create_user(
            username="dash-b2", password="pw123456", role="branch_staff",
        )
        self.admin_ms = BranchMembership.objects.create(user=self.admin, branch=self.branch)
        self.staff_ms = BranchMembership.objects.create(user=self.staff, branch=self.branch)
        self.inactive_ms = BranchMembership.objects.create(
            user=self.inactive_staff, branch=self.branch,
        )
        self.branch2_ms = BranchMembership.objects.create(
            user=self.branch2_member, branch=self.branch2,
        )
        self.admin_salary = EmployeeSalary.objects.create(
            branch_membership=self.admin_ms, base_salary=6000000,
            allowance=1000000, deduction=1000000, notes="ADMIN",
        )
        self.staff_salary = EmployeeSalary.objects.create(
            branch_membership=self.staff_ms, base_salary=3000000,
            allowance=0, deduction=0, notes="STAFF",
        )
        EmployeeSalary.objects.create(
            branch_membership=self.inactive_ms, base_salary=9000000,
            allowance=0, deduction=0,
        )
        self.product = Product.objects.create(
            code="dash-dish", name="Cơm thố", category="com", price=50000,
        )
        Ingredient.objects.create(
            branch=self.branch, name="Thịt", unit="kg",
            quantity=Decimal("10"), min_quantity=Decimal("1"), unit_price=100000,
        )
        ProductIngredient.objects.create(
            product=self.product, ingredient_name="Thịt",
            quantity_per_portion=Decimal("0.2"), unit="kg",
        )

    def post_json(self, url, payload):
        return self.client.post(
            url, data=json.dumps(payload), content_type="application/json",
        )

    def patch_json(self, url, payload):
        return self.client.patch(
            url, data=json.dumps(payload), content_type="application/json",
        )

    def delete_json(self, url, payload):
        return self.client.delete(
            url, data=json.dumps(payload), content_type="application/json",
        )

    def create_order(
        self, branch, total, quantity=1,
        payment_method=Order.PaymentMethod.CASH,
        payment_status=Order.PaymentStatus.PENDING,
        status=Order.Status.COMPLETED,
    ):
        order = Order.objects.create(
            customer=self.customer, branch=branch, payment_method=payment_method,
            payment_status=payment_status, recipient_name="Khách",
            recipient_phone="0912345678", delivery_address="Hà Nội",
            subtotal=total, delivery_fee=0, total=total, status=status,
        )
        OrderItem.objects.create(
            order=order, product=self.product, product_code=self.product.code,
            product_name=self.product.name, unit_price=self.product.price,
            quantity=quantity,
        )
        return order

    def test_admin_branch_stats_revenue_cogs_salaries_proration(self):
        self.create_order(self.branch, 100000, quantity=2)
        self.create_order(
            self.branch, 70000, quantity=1,
            payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PAID,
        )
        self.create_order(
            self.branch, 30000, quantity=1,
            payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PENDING,
        )
        self.create_order(self.branch, 40000, status=Order.Status.CANCELLED)
        self.create_order(self.branch2, 200000)
        self.create_order(self.branch, 1000, status=Order.Status.PENDING)

        table = Table.objects.create(branch=self.branch, name="B1")
        DineInOrder.objects.create(
            branch=self.branch, table=table, status=DineInOrder.Status.COMPLETED,
            payment_status=DineInOrder.PaymentStatus.PAID,
            payment_method=DineInOrder.PaymentMethod.CASH, total=30000,
        )
        DineInOrder.objects.create(
            branch=self.branch, table=table, status=DineInOrder.Status.COMPLETED,
            payment_status=DineInOrder.PaymentStatus.PENDING, total=99000,
        )
        DineInOrder.objects.create(
            branch=self.branch, table=table, status=DineInOrder.Status.PENDING,
            total=10000,
        )

        self.client.force_login(self.admin)
        stats_url = reverse("api_admin_branch_stats")
        self.assertEqual(self.client.get(stats_url).status_code, 403)
        self.assertEqual(self.client.get(reverse("api_admin_salaries")).status_code, 403)
        self.assertEqual(self.client.get(reverse("api_admin_branches")).status_code, 403)
        self.assertEqual(self.client.get(reverse("api_admin_users")).status_code, 403)
        self.assertEqual(
            self.post_json(reverse("api_admin_salaries"), {"user_id": self.staff.id}).status_code,
            403,
        )
        self.assertEqual(
            self.patch_json(reverse("api_admin_branches"), {"branch_id": self.branch.pk, "is_active": False}).status_code,
            403,
        )

        self.client.force_login(self.super_admin)
        response = self.client.get(stats_url, {"days": "7"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["days"], 7)
        self.assertTrue(data["updated_at"])
        self.assertIn("COGS", data["note"])
        self.assertEqual(data["summary"], {
            "total_revenue": 400000.0,
            "total_cogs": 60000.0,
            "total_salaries": 2100000.0,
            "total_monthly_salaries": 9000000.0,
            "total_net_profit": -1760000.0,
            "total_orders": 4,
            "branch_count": 2,
        })
        self.assertEqual(len(data["employees"]), 4)

        closed = data["branches"][0]
        opened = data["branches"][1]
        self.assertEqual(closed["id"], str(self.branch2.pk))
        self.assertEqual(closed["name"], "Ba Đình")
        self.assertEqual(closed["revenue"], 200000.0)
        self.assertEqual(closed["cogs"], 0.0)
        self.assertEqual(closed["salaries"], 0.0)
        self.assertEqual(closed["monthly_salaries"], 0.0)
        self.assertEqual(closed["net_profit"], 200000.0)
        self.assertEqual(closed["completed_orders"], 1)
        self.assertEqual(closed["staff_count"], 1)
        self.assertEqual(closed["active_orders"], 0)
        self.assertEqual(closed["active_dine_in"], 0)
        self.assertEqual(closed["load"], 0)
        self.assertEqual(closed["pct_load"], 0)
        self.assertEqual(closed["recent_dispatch"], [])
        self.assertIsNone(closed["avg_dispatch_score"])
        self.assertEqual(closed["dispatch_count"], 0)
        self.assertEqual(sum(closed["daily_revenue"]), 200000.0)
        self.assertEqual(len(closed["daily_revenue"]), 7)

        self.assertEqual(opened["id"], str(self.branch.pk))
        self.assertEqual(opened["name"], "Cầu Giấy")
        self.assertEqual(opened["revenue"], 200000.0)
        self.assertEqual(opened["cogs"], 60000.0)
        self.assertTrue(opened["cogs_estimated"])
        self.assertEqual(opened["salaries"], 2100000.0)
        self.assertEqual(opened["monthly_salaries"], 9000000.0)
        self.assertEqual(opened["net_profit"], -1960000.0)
        self.assertEqual(opened["completed_orders"], 3)
        self.assertEqual(opened["staff_count"], 2)
        self.assertEqual(opened["active_orders"], 1)
        self.assertEqual(opened["active_dine_in"], 1)
        self.assertEqual(opened["load"], 2)
        self.assertEqual(opened["pct_load"], 20)
        self.assertEqual(opened["max_capacity"], 10)
        self.assertEqual(sum(opened["daily_revenue"]), 200000.0)

        employees = data["employees"]
        inactive_row = next(e for e in employees if e["id"] == str(self.inactive_staff.id))
        self.assertFalse(inactive_row["is_active"])
        self.assertEqual(inactive_row["base_salary"], 9000000.0)
        self.assertEqual(inactive_row["role"], "Nhân viên chi nhánh")
        self.assertEqual(inactive_row["branch"], str(self.branch.pk))
        self.assertEqual(inactive_row["branch_name"], "Cầu Giấy")
        admin_row = next(e for e in employees if e["id"] == str(self.admin.id))
        self.assertEqual(admin_row["role"], "Quản trị chi nhánh")
        self.assertEqual(admin_row["net_salary"], 6000000.0)
        self.assertEqual(admin_row["email"], "—")
        self.assertTrue(admin_row["updated_at"])

        two_weeks = self.client.get(stats_url, {"days": "14"}).json()
        self.assertEqual(two_weeks["days"], 14)
        self.assertEqual(two_weeks["summary"]["total_salaries"], 4200000.0)
        self.assertEqual(two_weeks["summary"]["total_monthly_salaries"], 9000000.0)
        self.assertEqual(two_weeks["summary"]["total_net_profit"], -3860000.0)
        opened_two_weeks = next(
            b for b in two_weeks["branches"] if b["id"] == str(self.branch.pk)
        )
        self.assertEqual(opened_two_weeks["salaries"], 4200000.0)
        self.assertEqual(opened_two_weeks["net_profit"], -4060000.0)
        self.assertEqual(len(opened_two_weeks["daily_revenue"]), 14)

        fallback = self.client.get(stats_url, {"days": "abc"})
        self.assertEqual(fallback.status_code, 200)
        self.assertEqual(fallback.json()["days"], 7)
        not_allowed = self.client.get(stats_url, {"days": "1"})
        self.assertEqual(not_allowed.json()["days"], 7)

    def test_admin_salaries_crud_and_validation(self):
        url = reverse("api_admin_salaries")
        self.client.force_login(self.super_admin)
        listing = self.client.get(url)
        self.assertEqual(listing.status_code, 200)
        rows = {row["id"]: row for row in listing.json()["employees"]}
        self.assertEqual(len(rows), 4)
        admin_row = rows[str(self.admin.id)]
        self.assertEqual(admin_row["full_name"], "dash-admin")
        self.assertEqual(admin_row["username"], "dash-admin")
        self.assertEqual(admin_row["role"], "Quản trị chi nhánh")
        self.assertEqual(admin_row["branch"], str(self.branch.pk))
        self.assertEqual(admin_row["branch_name"], "Cầu Giấy")
        self.assertTrue(admin_row["is_active"])
        self.assertEqual(admin_row["email"], "—")
        self.assertEqual(admin_row["base_salary"], 6000000.0)
        self.assertEqual(admin_row["allowance"], 1000000.0)
        self.assertEqual(admin_row["deduction"], 1000000.0)
        self.assertEqual(admin_row["net_salary"], 6000000.0)
        self.assertEqual(admin_row["notes"], "ADMIN")
        self.assertTrue(admin_row["has_salary"])
        self.assertTrue(admin_row["updated_at"])

        nosalary = User.objects.create_user(
            username="dash-nosal", first_name="Lan", last_name="Trần",
            email="lan@example.com", role="delivery", password="pw123456",
        )
        nosalary_ms = BranchMembership.objects.create(user=nosalary, branch=self.branch)
        rows = {
            row["id"]: row
            for row in self.client.get(url).json()["employees"]
        }
        empty_row = rows[str(nosalary.id)]
        self.assertFalse(empty_row["has_salary"])
        self.assertEqual(empty_row["full_name"], "Lan Trần")
        self.assertEqual(empty_row["role"], "Nhân viên giao hàng")
        self.assertEqual(empty_row["email"], "lan@example.com")
        self.assertEqual(empty_row["base_salary"], 0.0)
        self.assertEqual(empty_row["allowance"], 0.0)
        self.assertEqual(empty_row["deduction"], 0.0)
        self.assertEqual(empty_row["net_salary"], 0.0)
        self.assertEqual(empty_row["notes"], "")
        self.assertEqual(empty_row["updated_at"], "")
        self.assertEqual(rows[str(self.branch2_member.id)]["branch_name"], "Ba Đình")

        invalid_saves = [
            ({}, 400),
            ({"user_id": "abc"}, 400),
            ({"user_id": True}, 400),
            ({"user_id": 999999}, 404),
            ({"user_id": self.customer.id}, 400),
            ({"user_id": nosalary.id, "base_salary": -1}, 400),
            ({"user_id": nosalary.id, "base_salary": "abc"}, 400),
            ({"user_id": nosalary.id, "base_salary": "100.5"}, 400),
            ({"user_id": nosalary.id, "base_salary": 1000000, "allowance": -1}, 400),
            ({"user_id": nosalary.id, "base_salary": 1000000, "allowance": 0, "deduction": 2000000}, 400),
            ({"user_id": nosalary.id, "base_salary": 1000000, "notes": "x" * 501}, 400),
            ({"user_id": nosalary.id, "base_salary": 1000000, "notes": 123}, 400),
        ]
        for payload, expected_status in invalid_saves:
            self.assertEqual(
                self.post_json(url, payload).status_code, expected_status, payload,
            )
        self.assertFalse(EmployeeSalary.objects.filter(branch_membership=nosalary_ms).exists())

        created = self.post_json(url, {
            "user_id": str(nosalary.id), "base_salary": 4000000,
            "allowance": 500000, "deduction": 200000, "notes": "  Mới vào  ",
        })
        self.assertEqual(created.status_code, 200)
        created_body = created.json()
        self.assertTrue(created_body["success"])
        self.assertTrue(created_body["created"])
        employee = created_body["employee"]
        self.assertEqual(employee["id"], str(nosalary.id))
        self.assertEqual(employee["full_name"], "Lan Trần")
        self.assertEqual(employee["branch"], str(self.branch.pk))
        self.assertEqual(employee["branch_name"], "Cầu Giấy")
        self.assertEqual(employee["base_salary"], 4000000.0)
        self.assertEqual(employee["allowance"], 500000.0)
        self.assertEqual(employee["deduction"], 200000.0)
        self.assertEqual(employee["net_salary"], 4300000.0)
        self.assertEqual(employee["notes"], "Mới vào")
        self.assertTrue(employee["has_salary"])
        salary = EmployeeSalary.objects.get(branch_membership=nosalary_ms)
        self.assertEqual(salary.base_salary, Decimal("4000000"))
        self.assertEqual(salary.net_salary, Decimal("4300000"))
        self.assertEqual(salary.notes, "Mới vào")

        updated = self.post_json(url, {
            "user_id": nosalary.id, "base_salary": 4500000,
            "allowance": 500000, "deduction": 200000, "notes": "Tăng lương",
        })
        self.assertEqual(updated.status_code, 200)
        updated_body = updated.json()
        self.assertTrue(updated_body["success"])
        self.assertFalse(updated_body["created"])
        self.assertEqual(updated_body["employee"]["net_salary"], 4800000.0)
        self.assertEqual(updated_body["employee"]["notes"], "Tăng lương")
        self.assertEqual(EmployeeSalary.objects.filter(branch_membership=nosalary_ms).count(), 1)

        for payload, expected_status in (
            ({}, 400),
            ({"user_id": "abc"}, 400),
            ({"user_id": 999999}, 404),
            ({"user_id": self.customer.id}, 400),
        ):
            self.assertEqual(
                self.delete_json(url, payload).status_code, expected_status, payload,
            )

        removed = self.delete_json(url, {"user_id": nosalary.id})
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.json(), {"success": True, "message": "Đã xóa lương."})
        self.assertFalse(EmployeeSalary.objects.filter(branch_membership=nosalary_ms).exists())
        removed_again = self.delete_json(url, {"user_id": nosalary.id})
        self.assertEqual(removed_again.status_code, 200)
        self.assertTrue(removed_again.json()["success"])

        admin_removed = self.delete_json(url, {"user_id": self.admin.id})
        self.assertEqual(admin_removed.status_code, 200)
        self.assertFalse(EmployeeSalary.objects.filter(pk=self.admin_salary.pk).exists())

    def test_admin_branches_and_users_validation(self):
        self.create_order(self.branch, 1000, status=Order.Status.PENDING)
        self.create_order(self.branch, 1000, status=Order.Status.DELIVERING)
        self.create_order(self.branch, 1000, status=Order.Status.COMPLETED)
        self.client.force_login(self.super_admin)

        branches_url = reverse("api_admin_branches")
        branches_res = self.client.get(branches_url)
        self.assertEqual(branches_res.status_code, 200)
        branches = {row["id"]: row for row in branches_res.json()["branches"]}
        self.assertEqual(branches["ALL"]["name"], "Hộp chung (Chờ điều phối)")
        branch_row = branches[str(self.branch.pk)]
        self.assertEqual(branch_row["name"], "Cầu Giấy")
        self.assertEqual(branch_row["active_orders"], 2)
        self.assertEqual(branch_row["staff_count"], 2)
        self.assertTrue(branch_row["is_active"])
        self.assertTrue(branch_row["is_accepting_orders"])
        self.assertEqual(branch_row["max_capacity"], 10)
        self.assertEqual(branch_row["phone"], "Chưa có")
        self.assertEqual(branch_row["address"], "Hà Nội")
        self.assertEqual(branches[str(self.branch2.pk)]["staff_count"], 1)

        invalid_patches = [
            ({}, 400),
            ({"branch_id": "ALL", "is_active": False}, 400),
            ({"branch_id": "abc", "is_active": False}, 400),
            ({"branch_id": True, "is_active": False}, 400),
            ({"branch_id": 999999, "is_active": False}, 404),
            ({"branch_id": self.branch.pk}, 400),
            ({"branch_id": self.branch.pk, "is_active": "false"}, 400),
            ({"branch_id": self.branch.pk, "is_accepting_orders": 0}, 400),
        ]
        for payload, expected_status in invalid_patches:
            self.assertEqual(
                self.patch_json(branches_url, payload).status_code,
                expected_status,
                payload,
            )
        self.branch.refresh_from_db()
        self.assertTrue(self.branch.is_active)
        self.assertTrue(self.branch.is_accepting_orders)

        stop_accepting = self.patch_json(branches_url, {
            "branch_id": str(self.branch.pk), "is_accepting_orders": False,
        })
        self.assertEqual(stop_accepting.status_code, 200)
        self.assertTrue(stop_accepting.json()["success"])
        self.branch.refresh_from_db()
        self.assertFalse(self.branch.is_accepting_orders)
        self.assertTrue(self.branch.is_active)

        close_branch = self.patch_json(branches_url, {
            "branch_id": self.branch.pk, "is_active": False,
            "is_accepting_orders": False,
        })
        self.assertEqual(close_branch.status_code, 200)
        self.branch.refresh_from_db()
        self.assertFalse(self.branch.is_active)
        self.assertFalse(self.branch.is_accepting_orders)

        users_url = reverse("api_admin_users")
        users_res = self.client.get(users_url)
        self.assertEqual(users_res.status_code, 200)
        users = {row["id"]: row for row in users_res.json()["users"]}
        root_row = users[str(self.super_admin.id)]
        self.assertEqual(root_row["role"], "Quản trị tổng")
        self.assertEqual(root_row["branch"], "—")
        self.assertEqual(root_row["email"], "Chưa có email")
        self.assertRegex(root_row["date_joined"], r"^\d{2}\.\d{2}\.\d{4}$")
        self.assertTrue(root_row["is_active"])
        staff_row = users[str(self.staff.id)]
        self.assertEqual(staff_row["role"], "Nhân viên chi nhánh")
        self.assertEqual(staff_row["branch"], "Cầu Giấy")
        self.assertEqual(staff_row["full_name"], "dash-staff")

        invalid_user_patches = [
            ({}, 400),
            ({"user_id": "abc", "is_active": False}, 400),
            ({"user_id": self.staff.id}, 400),
            ({"user_id": self.staff.id, "is_active": "no"}, 400),
            ({"user_id": self.staff.id, "is_active": 0}, 400),
            ({"user_id": 999999, "is_active": False}, 404),
            ({"user_id": self.super_admin.id, "is_active": False}, 400),
        ]
        for payload, expected_status in invalid_user_patches:
            self.assertEqual(
                self.patch_json(users_url, payload).status_code,
                expected_status,
                payload,
            )
        self.super_admin.refresh_from_db()
        self.assertTrue(self.super_admin.is_active)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

        locked = self.patch_json(users_url, {
            "user_id": str(self.staff.id), "is_active": False,
        })
        self.assertEqual(locked.status_code, 200)
        self.assertTrue(locked.json()["success"])
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

        unlocked = self.patch_json(users_url, {
            "user_id": self.staff.id, "is_active": True,
        })
        self.assertEqual(unlocked.status_code, 200)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)


class BranchFinanceReportApiTests(BranchApiRegressionBase):
    def setUp(self):
        super().setUp()
        EmployeeSalary.objects.create(
            branch_membership=self.admin.branch_membership,
            base_salary=Decimal("6000000"), allowance=Decimal("1000000"),
            deduction=Decimal("1000000"), notes="ADMIN",
        )
        EmployeeSalary.objects.create(
            branch_membership=self.staff.branch_membership,
            base_salary=Decimal("3000000"), allowance=Decimal("0"),
            deduction=Decimal("0"),
        )
        EmployeeSalary.objects.create(
            branch_membership=self.other_admin.branch_membership,
            base_salary=Decimal("9000000"), allowance=Decimal("0"),
            deduction=Decimal("0"),
        )
        self.inactive_member = User.objects.create_user(
            username="fin-inactive", role="branch_staff", is_active=False,
        )
        BranchMembership.objects.create(user=self.inactive_member, branch=self.branch)
        EmployeeSalary.objects.create(
            branch_membership=self.inactive_member.branch_membership,
            base_salary=Decimal("9000000"), allowance=Decimal("0"),
            deduction=Decimal("0"),
        )
        self.dish_a = self.product
        self.dish_b = Product.objects.create(
            code="fin-drink", name="Trà đào", category="drink", price=15000,
        )
        self.dish_c = Product.objects.create(
            code="fin-sweet", name="Chè khúc bạch", category="sweet", price=20000,
        )
        self.table = Table.objects.create(branch=self.branch, name="Bàn BC")
        self.other_table = Table.objects.create(
            branch=self.other_branch, name="Bàn BC",
        )

    def create_online_order(
        self, *, branch=None, total=100000, status=Order.Status.COMPLETED,
        payment_method=Order.PaymentMethod.CASH,
        payment_status=Order.PaymentStatus.PENDING,
        items=(), created_at=None,
    ):
        order = Order.objects.create(
            customer=self.customer,
            branch=branch or self.branch,
            status=status,
            payment_method=payment_method,
            payment_status=payment_status,
            recipient_name="Khách báo cáo",
            recipient_phone="0912345678",
            delivery_address="Hà Nội",
            subtotal=total,
            delivery_fee=0,
            total=total,
        )
        for product, quantity, unit_price in items:
            OrderItem.objects.create(
                order=order, product=product, product_code=product.code,
                product_name=product.name, unit_price=unit_price, quantity=quantity,
            )
        if created_at is not None:
            Order.objects.filter(pk=order.pk).update(created_at=created_at)
        return order

    def create_dine_in_order(
        self, *, branch=None, table=None, total=80000,
        status=DineInOrder.Status.COMPLETED,
        payment_method=DineInOrder.PaymentMethod.CASH,
        payment_status=DineInOrder.PaymentStatus.PAID,
        items=(), updated_at=None,
    ):
        target_branch = branch or self.branch
        order = DineInOrder.objects.create(
            branch=target_branch,
            table=table or (
                self.other_table if target_branch == self.other_branch else self.table
            ),
            status=status,
            payment_method=payment_method,
            payment_status=payment_status,
            total=total,
        )
        for product, quantity, unit_price in items:
            DineInOrderItem.objects.create(
                order=order, product=product, product_name=product.name,
                unit_price=unit_price, quantity=quantity,
            )
        if updated_at is not None:
            DineInOrder.objects.filter(pk=order.pk).update(updated_at=updated_at)
        return order

    def create_purchase(self, *, branch=None, total=150000, note="", created_at=None):
        log = PurchaseLog.objects.create(
            branch=branch or self.branch,
            code="NH-FIN-" + uuid.uuid4().hex[:10].upper(),
            note=note,
            total_amount=Decimal(str(total)),
            details=[],
        )
        if created_at is not None:
            PurchaseLog.objects.filter(pk=log.pk).update(created_at=created_at)
        return log

    def seed_finance_scenarios(self):
        now = timezone.now()
        old = now - timedelta(days=10)
        self.create_online_order(
            total=100000, payment_method=Order.PaymentMethod.CASH,
            items=[(self.dish_a, 2, 30000), (self.dish_b, 1, 15000)],
        )
        self.create_online_order(
            total=200000, payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PAID,
            items=[(self.dish_a, 3, 30000)],
        )
        # Các đơn online không được tính doanh thu.
        self.create_online_order(
            total=110000, payment_method=Order.PaymentMethod.BANK_TRANSFER,
            payment_status=Order.PaymentStatus.PENDING,
            items=[(self.dish_c, 5, 20000)],
        )
        self.create_online_order(
            total=120000, status=Order.Status.CANCELLED,
            payment_method=Order.PaymentMethod.CASH,
            items=[(self.dish_c, 5, 20000)],
        )
        self.create_online_order(
            total=130000, status=Order.Status.DELIVERING,
            payment_method=Order.PaymentMethod.CASH,
            items=[(self.dish_c, 5, 20000)],
        )
        self.create_online_order(
            branch=self.other_branch, total=999000,
            payment_method=Order.PaymentMethod.CASH,
            items=[(self.dish_c, 9, 30000)],
        )
        self.create_online_order(
            total=70000, payment_method=Order.PaymentMethod.CASH,
            items=[(self.dish_a, 1, 70000)], created_at=old,
        )
        # Đơn tại bàn.
        self.create_dine_in_order(
            total=80000, payment_method=DineInOrder.PaymentMethod.CASH,
            payment_status=DineInOrder.PaymentStatus.PAID,
            items=[(self.dish_a, 1, 30000), (self.dish_c, 2, 20000)],
        )
        self.create_dine_in_order(
            total=120000, payment_method=DineInOrder.PaymentMethod.QR,
            payment_status=DineInOrder.PaymentStatus.PAID,
            items=[(self.dish_b, 4, 30000)],
        )
        # Các đơn tại bàn không được tính doanh thu.
        self.create_dine_in_order(
            total=90000, payment_method=DineInOrder.PaymentMethod.CASH,
            payment_status=DineInOrder.PaymentStatus.PENDING,
            items=[(self.dish_c, 3, 20000)],
        )
        self.create_dine_in_order(
            total=90000, status=DineInOrder.Status.CANCELLED,
            payment_method=DineInOrder.PaymentMethod.CASH,
            payment_status=DineInOrder.PaymentStatus.PAID,
            items=[(self.dish_c, 3, 20000)],
        )
        self.create_dine_in_order(
            branch=self.other_branch, table=self.other_table, total=500000,
            payment_method=DineInOrder.PaymentMethod.CASH,
            payment_status=DineInOrder.PaymentStatus.PAID,
            items=[(self.dish_c, 5, 20000)],
        )
        self.create_dine_in_order(
            total=60000, payment_method=DineInOrder.PaymentMethod.CASH,
            payment_status=DineInOrder.PaymentStatus.PAID,
            items=[(self.dish_b, 2, 30000)], updated_at=old,
        )
        # Phiếu nhập hàng.
        self.create_purchase(total=150000, note="Nhập rau", created_at=now)
        self.create_purchase(total=50000, note="Nhập cũ", created_at=old)
        self.create_purchase(
            branch=self.other_branch, total=999999,
            note="Chi nhánh khác", created_at=now,
        )

    def test_permissions_ranges_and_payroll_visibility(self):
        url = reverse("branch_finance_report")
        today = timezone.localdate()

        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_login(self.shipper)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.staff)
        self.assertEqual(self.post_json(url, {}).status_code, 405)

        staff_default = self.client.get(url)
        self.assertEqual(staff_default.status_code, 200)
        staff_data = staff_default.json()
        self.assertEqual(staff_data["branch"]["id"], self.branch.id)
        self.assertEqual(staff_data["range"], "7d")
        self.assertEqual(staff_data["range_label"], "7 ngày gần nhất")
        self.assertEqual(staff_data["days"], 7)
        self.assertEqual(len(staff_data["series"]), 7)
        self.assertEqual(
            staff_data["date_from"], (today - timedelta(days=6)).isoformat(),
        )
        self.assertEqual(staff_data["date_to"], today.isoformat())
        self.assertEqual(
            staff_data["date_from_display"],
            (today - timedelta(days=6)).strftime("%d/%m/%Y"),
        )
        self.assertEqual(
            staff_data["date_to_display"], today.strftime("%d/%m/%Y"),
        )
        self.assertTrue(staff_data["updated_at"])
        self.assertFalse(staff_data["can_view_payroll"])
        for key in ("salary_cost", "monthly_salary_total", "profit", "profit_margin"):
            self.assertNotIn(key, staff_data["summary"])
        for key in (
            "revenue", "online_revenue", "dine_in_revenue", "completed_orders",
            "online_orders", "dine_in_orders", "avg_order_value",
            "revenue_per_day", "purchase_cost", "purchase_count", "total_cost",
        ):
            self.assertIn(key, staff_data["summary"])
        for row in staff_data["series"]:
            self.assertEqual(
                set(row),
                {"date", "label", "revenue", "revenue_online", "revenue_dine_in",
                 "purchase_cost", "total_cost", "orders"},
            )
        self.assertEqual(
            [row["code"] for row in staff_data["expense_breakdown"]], ["purchase"],
        )

        self.client.force_login(self.admin)
        admin_data = self.client.get(url, {"range": ""}).json()
        self.assertEqual(admin_data["range"], "7d")
        self.assertTrue(admin_data["can_view_payroll"])
        self.assertEqual(
            set(admin_data["summary"]),
            {
                "revenue", "online_revenue", "dine_in_revenue", "completed_orders",
                "online_orders", "dine_in_orders", "avg_order_value",
                "revenue_per_day", "purchase_cost", "purchase_count", "total_cost",
                "salary_cost", "monthly_salary_total", "profit", "profit_margin",
            },
        )
        # Lương tháng 9.000.000đ (bỏ qua thành viên đã khóa và chi nhánh khác).
        self.assertEqual(admin_data["summary"]["monthly_salary_total"], 9000000)
        self.assertEqual(admin_data["summary"]["salary_cost"], 2100000)
        self.assertEqual(
            [row["code"] for row in admin_data["expense_breakdown"]],
            ["purchase", "payroll"],
        )
        for row in admin_data["series"]:
            self.assertIn("payroll_cost", row)
            self.assertIn("profit", row)

        expectations = {
            "today": (1, today, today, "Hôm nay"),
            "7d": (7, today - timedelta(days=6), today, "7 ngày gần nhất"),
            "30d": (30, today - timedelta(days=29), today, "30 ngày gần nhất"),
            "month": (
                today.day, today.replace(day=1), today,
                f"Tháng {today.month:02d}/{today.year}",
            ),
        }
        for key, (days, first_day, last_day, label) in expectations.items():
            payload = self.client.get(url, {"range": key}).json()
            self.assertEqual(payload["range"], key)
            self.assertEqual(payload["range_label"], label)
            self.assertEqual(payload["days"], days)
            self.assertEqual(len(payload["series"]), days)
            self.assertEqual(payload["date_from"], first_day.isoformat())
            self.assertEqual(payload["date_to"], last_day.isoformat())
            self.assertEqual(payload["series"][0]["date"], first_day.isoformat())
            self.assertEqual(payload["series"][-1]["date"], last_day.isoformat())

        for user in (self.admin, self.staff):
            self.client.force_login(user)
            for bad_range in ("year", "60d", "0", "7D", "month-1"):
                self.assertEqual(
                    self.client.get(url, {"range": bad_range}).status_code,
                    400, bad_range,
                )

    def test_report_revenue_expense_series_and_staff_redaction(self):
        self.seed_finance_scenarios()
        url = reverse("branch_finance_report")

        self.client.force_login(self.admin)
        report = self.client.get(url, {"range": "7d"}).json()
        summary = report["summary"]
        self.assertEqual(summary["revenue"], 500000)
        self.assertEqual(summary["online_revenue"], 300000)
        self.assertEqual(summary["dine_in_revenue"], 200000)
        self.assertEqual(summary["completed_orders"], 4)
        self.assertEqual(summary["online_orders"], 2)
        self.assertEqual(summary["dine_in_orders"], 2)
        self.assertEqual(summary["avg_order_value"], 125000)
        self.assertEqual(summary["revenue_per_day"], 71429)
        self.assertEqual(summary["purchase_cost"], 150000)
        self.assertEqual(summary["purchase_count"], 1)
        self.assertEqual(summary["salary_cost"], 2100000)
        self.assertEqual(summary["monthly_salary_total"], 9000000)
        self.assertEqual(summary["total_cost"], 2250000)
        self.assertEqual(summary["profit"], -1750000)
        self.assertEqual(summary["profit_margin"], -350.0)

        series = report["series"]
        self.assertEqual(len(series), 7)
        today_row = series[-1]
        self.assertEqual(today_row["revenue"], 500000)
        self.assertEqual(today_row["revenue_online"], 300000)
        self.assertEqual(today_row["revenue_dine_in"], 200000)
        self.assertEqual(today_row["purchase_cost"], 150000)
        self.assertEqual(today_row["payroll_cost"], 300000)
        self.assertEqual(today_row["total_cost"], 450000)
        self.assertEqual(today_row["profit"], 50000)
        self.assertEqual(today_row["orders"], 4)
        for row in series[:-1]:
            self.assertEqual(row["revenue"], 0)
            self.assertEqual(row["purchase_cost"], 0)
            self.assertEqual(row["payroll_cost"], 300000)
            self.assertEqual(row["total_cost"], 300000)
            self.assertEqual(row["profit"], -300000)
            self.assertEqual(row["orders"], 0)
        self.assertEqual(sum(row["revenue"] for row in series), 500000)
        self.assertEqual(sum(row["total_cost"] for row in series), 2250000)

        methods = {row["code"]: row for row in report["payment_methods"]}
        self.assertEqual(list(methods), ["cod", "qr", "dine_cash", "dine_qr"])
        self.assertEqual(
            (methods["cod"]["count"], methods["cod"]["amount"], methods["cod"]["share"]),
            (1, 100000, 20.0),
        )
        self.assertEqual(
            (methods["qr"]["count"], methods["qr"]["amount"], methods["qr"]["share"]),
            (1, 200000, 40.0),
        )
        self.assertEqual(
            (
                methods["dine_cash"]["count"],
                methods["dine_cash"]["amount"],
                methods["dine_cash"]["share"],
            ),
            (1, 80000, 16.0),
        )
        self.assertEqual(
            (
                methods["dine_qr"]["count"],
                methods["dine_qr"]["amount"],
                methods["dine_qr"]["share"],
            ),
            (1, 120000, 24.0),
        )

        expenses = {row["code"]: row for row in report["expense_breakdown"]}
        self.assertEqual(expenses["purchase"]["amount"], 150000)
        self.assertEqual(expenses["purchase"]["share"], 6.7)
        self.assertEqual(expenses["payroll"]["amount"], 2100000)
        self.assertEqual(expenses["payroll"]["share"], 93.3)

        top_items = report["top_items"]
        self.assertEqual(
            [item["name"] for item in top_items],
            ["Cơm gà", "Trà đào", "Chè khúc bạch"],
        )
        self.assertEqual(
            [(item["quantity"], item["revenue"], item["quantity_share"]) for item in top_items],
            [(6, 180000, 46.2), (5, 135000, 38.5), (2, 40000, 15.4)],
        )

        recent = report["recent_transactions"]
        self.assertEqual(len(recent), 5)
        self.assertEqual(
            sorted(tx["type"] for tx in recent),
            ["expense", "income", "income", "income", "income"],
        )
        purchase_tx = next(tx for tx in recent if tx["kind"] == "purchase")
        self.assertEqual(purchase_tx["amount"], 150000)
        self.assertEqual(purchase_tx["subtitle"], "Nhập rau")
        self.assertTrue(purchase_tx["title"].startswith("Nhập hàng · NH-FIN-"))
        self.assertTrue(all(tx["at"] for tx in recent))
        self.assertTrue(all(tx["at_iso"] for tx in recent))
        self.assertEqual(
            sorted(tx["amount"] for tx in recent if tx["type"] == "income"),
            [80000, 100000, 120000, 200000],
        )
        self.assertNotIn("Chè khúc bạch", json.dumps(recent, ensure_ascii=False))

        # Nhân viên chi nhánh không thấy lương, tổng chi gồm lương hay lợi nhuận.
        self.client.force_login(self.staff)
        staff_report = self.client.get(url, {"range": "7d"}).json()
        self.assertFalse(staff_report["can_view_payroll"])
        staff_summary = staff_report["summary"]
        self.assertEqual(staff_summary["revenue"], 500000)
        self.assertEqual(staff_summary["purchase_cost"], 150000)
        self.assertEqual(staff_summary["total_cost"], 150000)
        self.assertEqual(staff_summary["completed_orders"], 4)
        self.assertEqual(staff_summary["avg_order_value"], 125000)
        for key in ("salary_cost", "monthly_salary_total", "profit", "profit_margin"):
            self.assertNotIn(key, staff_summary)
        self.assertEqual(staff_report["series"][-1]["total_cost"], 150000)
        for row in staff_report["series"]:
            self.assertNotIn("payroll_cost", row)
            self.assertNotIn("profit", row)
        self.assertEqual(
            [row["code"] for row in staff_report["expense_breakdown"]], ["purchase"],
        )
        self.assertEqual(staff_report["payment_methods"], report["payment_methods"])
        self.assertEqual(staff_report["top_items"], top_items)
        self.assertEqual(staff_report["recent_transactions"], recent)

    def test_30d_range_accumulates_old_entries_and_branch_isolation(self):
        self.seed_finance_scenarios()
        url = reverse("branch_finance_report")

        self.client.force_login(self.admin)
        report = self.client.get(url, {"range": "30d"}).json()
        summary = report["summary"]
        self.assertEqual(report["days"], 30)
        self.assertEqual(summary["revenue"], 630000)
        self.assertEqual(summary["online_revenue"], 370000)
        self.assertEqual(summary["dine_in_revenue"], 260000)
        self.assertEqual(summary["completed_orders"], 6)
        self.assertEqual(summary["online_orders"], 3)
        self.assertEqual(summary["dine_in_orders"], 3)
        self.assertEqual(summary["avg_order_value"], 105000)
        self.assertEqual(summary["revenue_per_day"], 21000)
        self.assertEqual(summary["purchase_cost"], 200000)
        self.assertEqual(summary["purchase_count"], 2)
        self.assertEqual(summary["salary_cost"], 9000000)
        self.assertEqual(summary["total_cost"], 9200000)
        self.assertEqual(summary["profit"], -8570000)
        self.assertEqual(summary["profit_margin"], -1360.3)

        methods = {row["code"]: row for row in report["payment_methods"]}
        self.assertEqual(
            (methods["cod"]["count"], methods["cod"]["amount"], methods["cod"]["share"]),
            (2, 170000, 27.0),
        )
        self.assertEqual(
            (methods["qr"]["count"], methods["qr"]["amount"], methods["qr"]["share"]),
            (1, 200000, 31.7),
        )
        self.assertEqual(
            (
                methods["dine_cash"]["count"],
                methods["dine_cash"]["amount"],
                methods["dine_cash"]["share"],
            ),
            (2, 140000, 22.2),
        )
        self.assertEqual(
            (
                methods["dine_qr"]["count"],
                methods["dine_qr"]["amount"],
                methods["dine_qr"]["share"],
            ),
            (1, 120000, 19.0),
        )

        top_items = report["top_items"]
        self.assertEqual(
            [item["name"] for item in top_items],
            ["Cơm gà", "Trà đào", "Chè khúc bạch"],
        )
        self.assertEqual(
            [(item["quantity"], item["revenue"], item["quantity_share"]) for item in top_items],
            [(7, 250000, 43.8), (7, 195000, 43.8), (2, 40000, 12.5)],
        )
        self.assertEqual(len(report["recent_transactions"]), 8)
        self.assertEqual(
            sorted(tx["amount"] for tx in report["recent_transactions"]),
            [50000, 60000, 70000, 80000, 100000, 120000, 150000, 200000],
        )
        self.assertTrue(
            any(tx["subtitle"] == "Nhập cũ" for tx in report["recent_transactions"]),
        )
        self.assertEqual(
            sum(row["purchase_cost"] for row in report["series"]), 200000,
        )

        # Chi nhánh khác chỉ thấy số liệu của mình (kể cả quỹ lương riêng).
        self.client.force_login(self.other_admin)
        other = self.client.get(url, {"range": "7d"}).json()
        self.assertEqual(other["branch"]["id"], self.other_branch.id)
        self.assertEqual(other["summary"]["revenue"], 1499000)
        self.assertEqual(other["summary"]["online_revenue"], 999000)
        self.assertEqual(other["summary"]["dine_in_revenue"], 500000)
        self.assertEqual(other["summary"]["completed_orders"], 2)
        self.assertEqual(other["summary"]["purchase_cost"], 999999)
        self.assertEqual(other["summary"]["purchase_count"], 1)
        self.assertEqual(other["summary"]["monthly_salary_total"], 9000000)
        self.assertEqual(other["summary"]["salary_cost"], 2100000)
        self.assertEqual(other["summary"]["total_cost"], 3099999)
        self.assertEqual(other["summary"]["profit"], -1600999)
        self.assertEqual(
            [item["name"] for item in other["top_items"]], ["Chè khúc bạch"],
        )
        self.assertEqual(len(other["recent_transactions"]), 3)

    def test_empty_branch_report_and_zero_states(self):
        branch = Branch.objects.create(
            name="Miêu Quán Trống", address="Hà Nội", max_capacity=10,
        )
        admin = User.objects.create_user(
            username="fin-empty-admin", password="pw123456", role="branch_admin",
        )
        staff = User.objects.create_user(
            username="fin-empty-staff", password="pw123456", role="branch_staff",
        )
        BranchMembership.objects.create(user=admin, branch=branch)
        BranchMembership.objects.create(user=staff, branch=branch)
        url = reverse("branch_finance_report")
        today = timezone.localdate()

        self.client.force_login(admin)
        report = self.client.get(url).json()
        self.assertEqual(report["branch"], {"id": branch.id, "name": "Miêu Quán Trống"})
        self.assertEqual(report["range"], "7d")
        self.assertEqual(report["days"], 7)
        self.assertTrue(report["can_view_payroll"])
        expected_summary = {
            "revenue": 0, "online_revenue": 0, "dine_in_revenue": 0,
            "completed_orders": 0, "online_orders": 0, "dine_in_orders": 0,
            "avg_order_value": 0, "revenue_per_day": 0, "purchase_cost": 0,
            "purchase_count": 0, "total_cost": 0, "salary_cost": 0,
            "monthly_salary_total": 0, "profit": 0, "profit_margin": 0,
        }
        self.assertEqual(report["summary"], expected_summary)
        self.assertEqual(len(report["series"]), 7)
        for row in report["series"]:
            self.assertEqual(row["revenue"], 0)
            self.assertEqual(row["total_cost"], 0)
            self.assertEqual(row["payroll_cost"], 0)
            self.assertEqual(row["profit"], 0)
            self.assertEqual(row["orders"], 0)
        self.assertEqual(report["payment_methods"], [])
        self.assertEqual(report["top_items"], [])
        self.assertEqual(report["recent_transactions"], [])
        self.assertEqual(
            report["expense_breakdown"],
            [
                {"code": "purchase", "name": "Nhập hàng", "amount": 0, "tone": "terra", "share": 0},
                {"code": "payroll", "name": "Lương phân bổ", "amount": 0, "tone": "ink", "share": 0},
            ],
        )
        month_report = self.client.get(url, {"range": "month"}).json()
        self.assertEqual(month_report["days"], today.day)
        self.assertEqual(month_report["date_from"], today.replace(day=1).isoformat())

        self.client.force_login(staff)
        staff_report = self.client.get(url).json()
        self.assertFalse(staff_report["can_view_payroll"])
        self.assertEqual(staff_report["summary"]["revenue"], 0)
        self.assertEqual(staff_report["summary"]["total_cost"], 0)
        for key in ("salary_cost", "monthly_salary_total", "profit", "profit_margin"):
            self.assertNotIn(key, staff_report["summary"])
        self.assertEqual(staff_report["expense_breakdown"], [
            {"code": "purchase", "name": "Nhập hàng", "amount": 0, "tone": "terra", "share": 0},
        ])
