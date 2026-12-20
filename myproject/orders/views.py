import json
import re
import os
import secrets
import requests
import secrets
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import urlencode

from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required

from accounts.models import BranchMembership
from branches.models import Branch, Ingredient, PurchaseLog
from orders.services.dispatch import is_valid_vn_coords, select_best_branch
from .models import (
    Cart, CartItem, DispatchLog, Order, OrderItem, OrderReview, Product, ProductIngredient,
    Table, DineInOrder, DineInOrderItem, PaymentTransaction,
    DineInPaymentTransaction,BranchProductAvailability,
)
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST
from django.conf import settings
from accounts.models import BranchMembership
from .sepay import build_checkout_data, checkout_configuration_error, valid_ipn_secret

DELIVERY_FEE = 15000

# [CHANGE] Helpers: chuẩn hóa URL ảnh Google Drive thành URL ảnh trực tiếp
_DRIVE_FILE_RE = re.compile(r'https?://drive\.google\.com/file/d/([a-zA-Z0-9_-]+)')
_DRIVE_OPEN_RE = re.compile(r'https?://drive\.google\.com/open\?id=([a-zA-Z0-9_-]+)')
_DRIVE_UC_RE   = re.compile(r'https?://drive\.google\.com/uc\?(?:export=download&)?id=([a-zA-Z0-9_-]+)')


def normalize_drive_url(url):
    """Chuẩn hóa link chia sẻ Google Drive thành URL ảnh trực tiếp.

    - drive.google.com/file/d/<ID>/view?...  -> lh3.googleusercontent.com/d/<ID>
    - drive.google.com/open?id=<ID>          -> lh3.googleusercontent.com/d/<ID>
    - drive.google.com/uc?id=<ID>            -> lh3.googleusercontent.com/d/<ID>
    - URL khác giữ nguyên.
    """
    if not url:
        return ""
    url = url.strip()
    for pattern in (_DRIVE_FILE_RE, _DRIVE_OPEN_RE, _DRIVE_UC_RE):
        match = pattern.match(url)
        if match:
            return f"https://lh3.googleusercontent.com/d/{match.group(1)}"
    return url


def customer_api(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Vui lòng đăng nhập để tiếp tục."}, status=401)
        if request.user.role != "customer":
            return JsonResponse({"error": "Chức năng này chỉ dành cho tài khoản khách hàng."}, status=403)
        return view(request, *args, **kwargs)
    return wrapped

def branch_api(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Vui lòng đăng nhập để tiếp tục."}, status=401)
        if request.user.role not in ("branch_admin", "branch_staff"):
            return JsonResponse({"error": "Chức năng này chỉ dành cho nhân viên chi nhánh."}, status=403)
        try:
            request.branch_membership = BranchMembership.objects.select_related("branch").get(
                user=request.user,
            )
        except BranchMembership.DoesNotExist:
            return JsonResponse({"error": "Tài khoản chưa được gán vào chi nhánh."}, status=403)
        if not request.branch_membership.branch.is_active:
            return JsonResponse({"error": "Chi nhánh của tài khoản hiện không hoạt động."}, status=403)
        return view(request, *args, **kwargs)
    return wrapped

def parse_json(request):
    try:
        data = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, JsonResponse({"error": "Dữ liệu gửi lên không hợp lệ."}, status=400)
    if not isinstance(data, dict):
        return None, JsonResponse({"error": "Dữ liệu gửi lên phải có định dạng đối tượng."}, status=400)
    return data, None

def text_value(data, key):
    value = data.get(key, "")
    return value.strip() if isinstance(value, str) else ""

def cart_payload(cart):
    items = list(
        cart.items.select_related("product")
        .filter(product__is_active=True)
        .order_by("product__name")
    )
    serialized = [
        {
            "product_code": item.product_id,
            "name": item.product.name,
            "category": item.product.category,
            "price": item.product.price,
            "quantity": item.quantity,
            "note": item.note,
            "line_total": item.product.price * item.quantity,
        }
        for item in items
    ]
    return {
        "items": serialized,
        "count": sum(item["quantity"] for item in serialized),
        "subtotal": sum(item["line_total"] for item in serialized),
    }

@require_http_methods(["GET"])
def product_list(request):
    products = Product.objects.filter(is_active=True).order_by("code")
    active_branch_count = Branch.objects.filter(is_active=True).count()
    unavailable_counts = dict(
        BranchProductAvailability.objects.filter(
            product__in=products,
            branch__is_active=True,
            status=BranchProductAvailability.Status.OUT_OF_STOCK,
        )
        .values("product_id")
        .annotate(count=Count("branch_id", distinct=True))
        .values_list("product_id", "count")
    )
    return JsonResponse(
        {
            "products": [
                {
                    "code": product.code,
                    "name": product.name,
                    "category": product.category,
                    "price": product.price,
                    "description": product.description,
                    "image_url": product.display_image_url,
                    "available_branches": max(0, active_branch_count - unavailable_counts.get(product.code, 0)),
                    "total_branches": active_branch_count,
                }
                for product in products
            ]
        }
    )


@login_required
@require_http_methods(["GET", "PATCH"])
def admin_product_list(request):
    if request.user.role != "super_admin":
        return JsonResponse({"error": "Chỉ quản trị viên tổng mới có quyền quản lý thực đơn."}, status=403)

    if request.method == "PATCH":
        data, error = parse_json(request)
        if error:
            return error
        code = str(data.get("code", "")).strip()
        if not code or not isinstance(data.get("is_active"), bool):
            return JsonResponse({"error": "Thiếu mã món hoặc trạng thái hoạt động hợp lệ."}, status=400)
        product = get_object_or_404(Product, code=code)
        product.is_active = data["is_active"]
        product.save(update_fields=["is_active"])
        return JsonResponse({"ok": True, "code": product.code, "is_active": product.is_active})

    products = Product.objects.all().order_by("code")
    active_branch_count = Branch.objects.filter(is_active=True).count()
    unavailable_counts = dict(
        BranchProductAvailability.objects.filter(
            product__in=products,
            branch__is_active=True,
            status=BranchProductAvailability.Status.OUT_OF_STOCK,
        )
        .values("product_id")
        .annotate(count=Count("branch_id", distinct=True))
        .values_list("product_id", "count")
    )
    return JsonResponse({
        "products": [
            {
                "code": product.code,
                "name": product.name,
                "category": product.category,
                "price": product.price,
                "description": product.description,
                "image_url": product.display_image_url,
                "is_active": product.is_active,
                "available_branches": max(0, active_branch_count - unavailable_counts.get(product.code, 0))
                if product.is_active else 0,
                "total_branches": active_branch_count,
            }
            for product in products
        ]
    })

def order_payload(order):
    status_label = (
        "Chờ thanh toán"
        if order.payment_method == Order.PaymentMethod.BANK_TRANSFER
        and order.payment_status != Order.PaymentStatus.PAID
        else order.get_status_display()
    )
    try:
        review = order.review
    except OrderReview.DoesNotExist:
        review = None
    return {
        "code": order.code,
        "status": order.status,
        "status_label": status_label,
        "payment_method": order.payment_method,
        "payment_method_label": order.get_payment_method_display(),
        "payment_status": order.payment_status,
        "payment_status_label": (
            "Thanh toán khi nhận hàng"
            if order.payment_method == Order.PaymentMethod.CASH
            and order.payment_status == Order.PaymentStatus.PENDING
            else order.get_payment_status_display()
        ),
        "recipient_name": order.recipient_name,
        "recipient_phone": order.recipient_phone,
        "delivery_address": order.delivery_address,
        "note": order.note,
        "subtotal": order.subtotal,
        "delivery_fee": order.delivery_fee,
        "total": order.total,
        "has_review": review is not None,
        "created_at": order.created_at.isoformat(),
        "branch_name": order.branch.name if order.branch_id else None,
        "accepted_at": order.accepted_at.isoformat() if order.accepted_at else None,
        "shipper_id": order.shipper_id,
        "shipper_name": (
            order.shipper.get_full_name() or order.shipper.username if order.shipper_id else None
        ),
        "shipper_phone": order.shipper.phone if order.shipper_id else None,
        "items": [
            {
                "product_code": item.product_code,
                "name": item.product_name,
                "unit_price": item.unit_price,
                "quantity": item.quantity,
                "note": item.note,
                "line_total": item.line_total,
            }
            for item in order.items.all()
        ],
    }

def masked_customer_identifier(customer):
    email = (customer.email or "").strip()
    identifier = email.partition("@")[0].strip() if "@" in email else ""
    if not identifier:
        identifier = (customer.username or "").strip()
    if len(identifier) <= 2:
        return identifier
    return identifier[0] + "*" * (len(identifier) - 2) + identifier[-1]

def review_payload(review):
    order = review.order
    return {
        "order_code": order.code,
        "reviewer": masked_customer_identifier(order.customer),
        "rating": review.rating,
        "comment": review.comment,
        "created_at": review.created_at.isoformat(),
        "items": [
            {
                "product_code": item.product_code,
                "name": item.product_name,
                "quantity": item.quantity,
            }
            for item in order.items.all()
        ],
    }

@require_http_methods(["GET"])
def product_reviews(request, product_code):
    if not Product.objects.filter(code=product_code, is_active=True).exists():
        return JsonResponse({"error": "Món ăn không tồn tại hoặc hiện không được bán."}, status=404)
    reviews = (
        OrderReview.objects.filter(order__items__product_code=product_code)
        .select_related("order__customer")
        .prefetch_related("order__items")
        .distinct()
    )
    return JsonResponse({"reviews": [review_payload(review) for review in reviews]})

@require_http_methods(["GET", "POST"])
@customer_api
def customer_reviews(request):
    if request.method == "GET":
        reviews = (
            OrderReview.objects.filter(order__customer=request.user)
            .select_related("order__customer")
            .prefetch_related("order__items")
        )
        return JsonResponse({"reviews": [review_payload(review) for review in reviews]})

    data, error = parse_json(request)
    if error:
        return error
    order_code = text_value(data, "order_code")
    comment = text_value(data, "comment")
    rating_value = data.get("rating")
    if isinstance(rating_value, bool):
        return JsonResponse({"error": "Điểm đánh giá phải từ 1 đến 5 sao."}, status=400)
    try:
        rating = int(rating_value)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Điểm đánh giá phải từ 1 đến 5 sao."}, status=400)
    if not 1 <= rating <= 5:
        return JsonResponse({"error": "Điểm đánh giá phải từ 1 đến 5 sao."}, status=400)
    if not comment:
        return JsonResponse({"error": "Vui lòng nhập nhận xét."}, status=400)
    if len(comment) > 1000:
        return JsonResponse({"error": "Nhận xét không được vượt quá 1000 ký tự."}, status=400)
    if not order_code:
        return JsonResponse({"error": "Không tìm thấy đơn hàng cần đánh giá."}, status=400)

    order = get_object_or_404(
        Order.objects.select_related("customer").prefetch_related("items"),
        code=order_code,
        customer=request.user,
    )
    if OrderReview.objects.filter(order=order).exists():
        return JsonResponse({"error": "Đơn hàng này đã được đánh giá."}, status=409)
    review = OrderReview.objects.create(order=order, rating=rating, comment=comment)
    return JsonResponse({"review": review_payload(review)}, status=201)

@require_http_methods(["GET"])
@branch_api
def branch_order_list(request):
    branch = request.branch_membership.branch
    shippers = (
        BranchMembership.objects.filter(
            branch=branch,
            user__role="delivery",
            user__is_active=True,
        )
        .select_related("user")
        .order_by("user__username")
    )
    active_shipper_loads = dict(
        Order.objects.filter(
            branch=branch,
            status=Order.Status.DELIVERING,
        ).values("shipper_id").annotate(total=Count("id")).values_list("shipper_id", "total")
    )
    orders = (
        Order.objects.filter(
            Q(branch=branch) | Q(branch__isnull=True, status=Order.Status.PENDING)
        ).filter(~Q(payment_method=Order.PaymentMethod.BANK_TRANSFER) | Q(
            payment_status=Order.PaymentStatus.PAID,
        ))
        .select_related("branch", "shipper")
        .prefetch_related("items")
    )
    return JsonResponse(
        {
            "branch": {
                "id": branch.pk,
                "name": branch.name,
                "address": branch.address,
                "phone": branch.phone,
                "is_accepting_orders": branch.is_accepting_orders,
            },
            "orders": [order_payload(order) for order in orders],
            "shippers": [
                {
                    "id": membership.user_id,
                    "name": membership.user.get_full_name() or membership.user.username,
                    "phone": membership.user.phone or "",
                    "active_orders": active_shipper_loads.get(membership.user_id, 0),
                }
                for membership in shippers
            ],
        }
    )

@require_http_methods(["PATCH"])
@branch_api
def update_branch_accepting_orders(request):
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được đổi trạng thái nhận đơn."}, status=403)

    payload, error_response = parse_json(request)
    if error_response:
        return error_response
    accepting = payload.get("is_accepting_orders")
    if not isinstance(accepting, bool):
        return JsonResponse({"error": "Trạng thái nhận đơn phải là true hoặc false."}, status=400)

    branch = request.branch_membership.branch
    branch.is_accepting_orders = accepting
    branch.save(update_fields=["is_accepting_orders"])
    return JsonResponse({"success": True, "is_accepting_orders": branch.is_accepting_orders})

@require_http_methods(["POST"])
@branch_api
def claim_branch_order(request, code):
    branch = request.branch_membership.branch
    now = timezone.now()    
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(code=code).first()
        if not order:
            return JsonResponse({"error": "Đơn hàng không tồn tại."}, status=404)
        if order.branch and order.branch != branch:
            return JsonResponse({"error": "Đơn đã được chi nhánh khác nhận."}, status=409)
        if order.status != Order.Status.PENDING:
            return JsonResponse({"error": "Đơn không còn chờ tiếp nhận."}, status=409)

        order.branch = branch
        order.accepted_by = request.user
        order.accepted_at = now
        order.status = Order.Status.CONFIRMED
        order.save()

        # Trừ kho và tự động cập nhật trạng thái món nếu hết nguyên liệu
        for item in order.items.all():
            if not item.product:
                continue
            recipes = ProductIngredient.objects.filter(product=item.product)
            for recipe in recipes:
                ing = Ingredient.objects.select_for_update().filter(
                    branch=branch, name__iexact=recipe.ingredient_name
                ).first()
                if ing:
                    total_deduct = recipe.quantity_per_portion * item.quantity
                    ing.quantity = max(0, ing.quantity - total_deduct)
                    ing.save()

        # TỰ ĐỘNG CHUYỂN SANG "HẾT MÓN" NẾU KHÔNG ĐỦ 1 PHẦN
        availabilities = BranchProductAvailability.objects.filter(branch=branch).select_related('product')
        for av in availabilities:
            if av.status == BranchProductAvailability.Status.OUT_OF_STOCK:
                continue
            
            recipes = ProductIngredient.objects.filter(product=av.product)
            can_make = True
            for recipe in recipes:
                ing = Ingredient.objects.filter(branch=branch, name__iexact=recipe.ingredient_name).first()
                if not ing or ing.quantity < recipe.quantity_per_portion:
                    can_make = False
                    break
            
            if not can_make:
                av.status = BranchProductAvailability.Status.OUT_OF_STOCK
                av.save()

    claimed = Order.objects.filter(
        code=code, branch__isnull=True, status=Order.Status.PENDING,
    ).filter(~Q(payment_method=Order.PaymentMethod.BANK_TRANSFER) | Q(payment_status=Order.PaymentStatus.PAID)).update(
        branch=branch, accepted_by=request.user, accepted_at=now, status=Order.Status.CONFIRMED,
    )
    if not claimed:
        return JsonResponse({"error": "Đơn đã được chi nhánh khác nhận hoặc không còn chờ tiếp nhận."}, status=409)
    
    order = Order.objects.select_related("branch", "shipper").prefetch_related("items").get(code=code)
    return JsonResponse({"order": order_payload(order)})

@require_http_methods(["POST"])
@branch_api
def assign_branch_shipper(request, code):
    data, error = parse_json(request)
    if error:
        return error
    shipper_id = data.get("shipper_id")
    if isinstance(shipper_id, bool) or not str(shipper_id).isdigit():
        return JsonResponse({"error": "Vui lòng chọn shipper hợp lệ."}, status=400)

    branch = request.branch_membership.branch
    shipper_membership = BranchMembership.objects.filter(
        user_id=int(shipper_id),
        branch=branch,
        user__role="delivery",
        user__is_active=True,
    ).first()
    if shipper_membership is None:
        return JsonResponse({"error": "Shipper không thuộc chi nhánh hoặc đã ngừng hoạt động."}, status=400)

    updated = Order.objects.filter(
        code=code,
        branch=branch,
        status=Order.Status.READY,
        shipper__isnull=True,
    ).update(
        shipper=shipper_membership.user,
        status=Order.Status.DELIVERING,
    )
    if not updated:
        return JsonResponse(
            {"error": "Đơn không còn sẵn sàng giao hoặc đã được phân công shipper."},
            status=409,
        )
    order = Order.objects.select_related("branch", "shipper").prefetch_related("items").get(code=code)
    return JsonResponse({"order": order_payload(order)})

@require_http_methods(["POST"])
@branch_api
def update_branch_order_status(request, code):
    data, error = parse_json(request)
    if error:
        return error
    next_status = text_value(data, "status")
    allowed_transitions = {
        Order.Status.CONFIRMED: Order.Status.PREPARING,
        Order.Status.PREPARING: Order.Status.READY,
        Order.Status.DELIVERING: Order.Status.COMPLETED,
    }
    if next_status not in allowed_transitions.values():
        return JsonResponse({"error": "Trạng thái tiếp theo không hợp lệ."}, status=400)

    branch = request.branch_membership.branch
    current_status = next(
        status for status, target in allowed_transitions.items() if target == next_status
    )
    with transaction.atomic():
        order_filter = Order.objects.select_for_update().filter(
            code=code,
            branch=branch,
            status=current_status,
        )
        if next_status == Order.Status.COMPLETED:
            order_filter = order_filter.filter(shipper__isnull=False)
        order = order_filter.first()
        if order is None:
            return JsonResponse(
                {"error": "Đơn không thuộc chi nhánh này hoặc trạng thái đã thay đổi."},
                status=409,
            )

        order.status = next_status
        order.save(update_fields=("status",))
        if (
            next_status == Order.Status.COMPLETED
            and order.payment_method == Order.PaymentMethod.CASH
        ):
            create_cod_payment_receipt(order)

    order = Order.objects.select_related("branch", "shipper").prefetch_related("items").get(pk=order.pk)
    return JsonResponse({"order": order_payload(order)})


def create_cod_payment_receipt(order):
    payment = order.payment_transactions.filter(
        status=PaymentTransaction.Status.PAID
    ).order_by("-created_at").first()
    if payment is None:
        order.payment_transactions.filter(
            status=PaymentTransaction.Status.PENDING
        ).update(status=PaymentTransaction.Status.VOIDED)
        paid_at = timezone.now()
        payment = PaymentTransaction.objects.create(
            order=order,
            invoice_number=f"{order.code}-COD-{secrets.token_hex(4).upper()}",
            amount=order.total,
            status=PaymentTransaction.Status.PAID,
            paid_at=paid_at,
        )
    order.payment_status = Order.PaymentStatus.PAID
    order.save(update_fields=("payment_status",))
    return payment


@require_POST
@branch_api
def confirm_branch_cod_payment(request, code):
    branch = request.branch_membership.branch
    with transaction.atomic():
        order = (
            Order.objects.select_for_update()
            .filter(
                code=code,
                branch=branch,
                status=Order.Status.COMPLETED,
            )
            .first()
        )
        if order is None:
            return JsonResponse(
                {"error": "Chỉ xác nhận thu tiền cho đơn đã hoàn thành thuộc chi nhánh."},
                status=409,
            )
        if order.payment_method != Order.PaymentMethod.CASH:
            return JsonResponse({"error": "Đơn này không thanh toán COD."}, status=400)
        payment = create_cod_payment_receipt(order)

    order = Order.objects.select_related("branch", "shipper").prefetch_related("items").get(pk=order.pk)
    return JsonResponse({
        "order": order_payload(order),
        "invoice_number": payment.invoice_number,
        "payment_status": payment.get_status_display(),
    })

@require_http_methods(["GET"])
@customer_api
def cart_detail(request):
    cart, _ = Cart.objects.get_or_create(customer=request.user)
    return JsonResponse(cart_payload(cart))

@require_http_methods(["POST", "PATCH", "DELETE"])
@customer_api
def cart_item(request, product_code):
    product = Product.objects.filter(code=product_code, is_active=True).first()
    if product is None:
        return JsonResponse({"error": "Món ăn không tồn tại hoặc hiện không được bán."}, status=404)
    cart, _ = Cart.objects.get_or_create(customer=request.user)

    if request.method == "DELETE":
        CartItem.objects.filter(cart=cart, product=product).delete()
        return JsonResponse(cart_payload(cart))

    data, error = parse_json(request)
    if error:
        return error
    raw_quantity = data.get("quantity", 1)
    if isinstance(raw_quantity, bool) or not str(raw_quantity).isdigit():
        return JsonResponse({"error": "Số lượng phải là số nguyên."}, status=400)
    quantity = int(raw_quantity)
    if quantity < 1 or quantity > 20:
        return JsonResponse({"error": "Mỗi món chỉ được đặt từ 1 đến 20 phần."}, status=400)
    note = text_value(data, "note")
    if len(note) > 500:
        return JsonResponse({"error": "Ghi chú món ăn vượt quá 500 ký tự."}, status=400)

    item, created = CartItem.objects.get_or_create(
        cart=cart,
        product=product,
        defaults={"quantity": quantity, "note": note},
    )
    if not created:
        item.quantity = min(20, item.quantity + quantity) if request.method == "POST" else quantity
        update_fields = ["quantity"]
        if "note" in data:
            item.note = note
            update_fields.append("note")
        item.save(update_fields=update_fields)
    return JsonResponse(cart_payload(cart))

@require_http_methods(["GET", "POST"])
@customer_api
def order_list_create(request):
    if request.method == "GET":
        orders = request.user.orders.select_related("branch").prefetch_related("items").all()
        return JsonResponse({"orders": [order_payload(order) for order in orders]})

    data, error = parse_json(request)
    if error:
        return error
    recipient_name = text_value(data, "recipient_name")
    recipient_phone = re.sub(r"\s+", "", text_value(data, "recipient_phone"))
    delivery_address = text_value(data, "delivery_address")
    note = text_value(data, "note")
    payment_method = text_value(data, "payment_method")

    raw_lat = data.get("delivery_lat")
    raw_lng = data.get("delivery_lng")
    if raw_lat is None or raw_lng is None:
        return JsonResponse({"error": "Vui lòng chọn vị trí giao hàng trên bản đồ."}, status=400)
    try:
        delivery_lat = float(raw_lat)
        delivery_lng = float(raw_lng)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Tọa độ giao hàng không hợp lệ."}, status=400)
    if not is_valid_vn_coords(delivery_lat, delivery_lng):
        return JsonResponse({"error": "Vị trí giao hàng nằm ngoài phạm vi phục vụ (Việt Nam)."}, status=400)

    if not recipient_name:
        return JsonResponse({"error": "Vui lòng nhập họ tên người nhận."}, status=400)
    if not re.fullmatch(r"0\d{9,10}", recipient_phone):
        return JsonResponse({"error": "Số điện thoại phải gồm 10 hoặc 11 chữ số và bắt đầu bằng 0."}, status=400)
    if not delivery_address:
        return JsonResponse({"error": "Vui lòng nhập địa chỉ giao hàng."}, status=400)
    if len(note) > 500 or len(delivery_address) > 500:
        return JsonResponse({"error": "Ghi chú hoặc địa chỉ vượt quá độ dài cho phép."}, status=400)
    if payment_method not in Order.PaymentMethod.values:
        return JsonResponse({"error": "Phương thức thanh toán không hợp lệ."}, status=400)
    if payment_method == Order.PaymentMethod.BANK_TRANSFER:
        config_error = checkout_configuration_error()
        if config_error:
            return JsonResponse({"error": config_error}, status=503)

    with transaction.atomic():
        cart = Cart.objects.select_for_update().filter(customer=request.user).first()
        if cart is None:
            return JsonResponse({"error": "Giỏ hàng đang trống."}, status=400)
        cart_items = list(cart.items.select_related("product").order_by("product_id"))
        if not cart_items:
            return JsonResponse({"error": "Giỏ hàng đang trống."}, status=400)
        if any(not item.product.is_active for item in cart_items):
            return JsonResponse({"error": "Một món trong giỏ hiện không còn được bán."}, status=400)

        subtotal = sum(item.product.price * item.quantity for item in cart_items)
        total = subtotal + DELIVERY_FEE
        if payment_method == Order.PaymentMethod.BANK_TRANSFER and total <= 0:
            return JsonResponse({"error": "Số tiền thanh toán phải lớn hơn 0."}, status=400)

        order = Order.objects.create(
            customer=request.user,
            payment_method=payment_method,
            recipient_name=recipient_name,
            recipient_phone=recipient_phone,
            delivery_address=delivery_address,
            delivery_lat=delivery_lat,
            delivery_lng=delivery_lng,
            note=note,
            subtotal=subtotal,
            delivery_fee=DELIVERY_FEE,
            total=total,
        )
        OrderItem.objects.bulk_create([
            OrderItem(
                order=order, product=item.product,
                product_code=item.product.code, product_name=item.product.name,
                unit_price=item.product.price, quantity=item.quantity, note=item.note,
            ) for item in cart_items
        ])
        cart.items.all().delete()

    best_branch, reason, breakdown = select_best_branch(order)
    if best_branch is not None:
        Order.objects.filter(code=order.code, branch__isnull=True).update(branch=best_branch)
        order.refresh_from_db()

    DispatchLog.objects.create(
        order=order,
        chosen_branch=order.branch,
        score=breakdown.get("score"),
        distance_km=breakdown.get("distance_km"),
        reason=reason,
        breakdown=breakdown,
    )

    return JsonResponse({
        "order": order_payload(order),
        "dispatch_breakdown": breakdown,
        "dispatch_reason": reason,
        "dispatch_chosen_branch_name": order.branch.name if order.branch_id else None,
    }, status=201)

@require_http_methods(["GET"])
@customer_api
def order_detail(request, code):
    order = get_object_or_404(
        Order.objects.select_related("branch").prefetch_related("items"),
        code=code,
        customer=request.user,
    )
    return JsonResponse({"order": order_payload(order)})

# ================= QUẢN LÝ NGUYÊN VẬT LIỆU =================
@require_http_methods(["GET", "POST"])
@branch_api
def branch_ingredient_list(request):
    branch = request.branch_membership.branch
    
    if request.method == "GET":
        items = Ingredient.objects.filter(branch=branch).order_by('name')
        return JsonResponse({
            "ingredients": [
                {
                    "id": i.id, 
                    "name": i.name, 
                    "unit": i.unit, 
                    "quantity": float(i.quantity), 
                    "min_quantity": float(i.min_quantity),
                    "unit_price": float(i.unit_price) if i.unit_price is not None else 0
                } for i in items
            ]
        })
        
    data, error = parse_json(request)
    if error: return error
    
    name = text_value(data, "name")
    unit = text_value(data, "unit")
    try:
        min_q = float(data.get("min_quantity", 0))
    except ValueError:
        min_q = 0
        
    # [CHANGE] Nhận đơn giá từ Frontend gửi lên
    try:
        unit_price = float(data.get("unit_price", 0))
    except ValueError:
        unit_price = 0
    
    if not name or not unit:
        return JsonResponse({"error": "Vui lòng nhập tên và đơn vị tính."}, status=400)
        
    item, created = Ingredient.objects.get_or_create(
        branch=branch, 
        name=name,
        defaults={
            "unit": unit, 
            "min_quantity": min_q,
            "unit_price": unit_price # [CHANGE] Lưu đơn giá vào DB
        }
    )
    
    if not created:
        return JsonResponse({"error": "Nguyên liệu này đã tồn tại trong chi nhánh."}, status=400)
        
    return JsonResponse({
        "id": item.id, "name": item.name, "unit": item.unit, 
        "quantity": float(item.quantity), "min_quantity": float(item.min_quantity),
        "unit_price": float(item.unit_price) if item.unit_price is not None else 0 # [CHANGE] Trả về đơn giá
    }, status=201)

@require_http_methods(["PATCH", "DELETE"])
@branch_api
def branch_ingredient_detail(request, pk):
    branch = request.branch_membership.branch
    item = get_object_or_404(Ingredient, pk=pk, branch=branch)
    
    if request.method == "DELETE":
        item.delete()
        return JsonResponse({"ok": True})
        
    data, error = parse_json(request)
    if error: return error
    
    if "quantity" in data:
        try: item.quantity = float(data["quantity"])
        except ValueError: pass
    if "min_quantity" in data:
        try: item.min_quantity = float(data["min_quantity"])
        except ValueError: pass
    if "name" in data:
        item.name = text_value(data, "name")
    if "unit" in data:
        item.unit = text_value(data, "unit")
        
    item.save()
    return JsonResponse({
        "id": item.id, "name": item.name, "unit": item.unit, 
        "quantity": float(item.quantity), "min_quantity": float(item.min_quantity)
    })

# ================= XỬ LÝ LƯU KHO & LỊCH SỬ NHẬP HÀNG =================
from decimal import Decimal

@require_http_methods(["POST"])
@branch_api
def branch_inventory_save(request):
    branch = request.branch_membership.branch
    data, error = parse_json(request)
    if error: return error
    
    items_data = data.get("items", [])
    note = data.get("note", "")

    if not items_data:
        return JsonResponse({"error": "Không có dữ liệu thay đổi."}, status=400)

    details = []
    total_cost = Decimal(0)

    try:
        with transaction.atomic():
            for item_data in items_data:
                ing = get_object_or_404(Ingredient, pk=item_data["id"], branch=branch)
                
                old_qty = Decimal(str(ing.quantity))
                old_price = Decimal(str(ing.unit_price)) if ing.unit_price else Decimal(0)
                action = item_data["action"]
                qty = Decimal(str(item_data["qty"]))
                new_price = Decimal(str(item_data.get("price", old_price)))

                if action == "add":
                    ing.quantity = old_qty + qty
                    total_cost += qty * new_price
                elif action == "sub":
                    ing.quantity = max(Decimal(0), old_qty - qty)
                    
                ing.unit_price = new_price
                ing.save()

                details.append({
                    "name": ing.name,
                    "unit": ing.unit,
                    "action": action,
                    "qty_changed": float(qty),
                    "old_qty": float(old_qty),
                    "new_qty": float(ing.quantity),
                    "old_price": float(old_price),
                    "new_price": float(new_price)
                })

            code = f"NH-{timezone.localdate():%Y%m%d}-{secrets.token_hex(2).upper()}"
            
            PurchaseLog.objects.create(
                branch=branch,
                code=code,
                note=note,
                total_amount=total_cost,
                details=details
            )

            availabilities = BranchProductAvailability.objects.filter(branch=branch).select_related('product')
            for av in availabilities:
                if av.status == BranchProductAvailability.Status.OUT_OF_STOCK:
                    continue 
                
                recipes = ProductIngredient.objects.filter(product=av.product)
                can_make = True
                for recipe in recipes:
                    ing = Ingredient.objects.filter(branch=branch, name__iexact=recipe.ingredient_name).first()
                    if not ing or ing.quantity < recipe.quantity_per_portion:
                        can_make = False
                        break
                
                if not can_make:
                    av.status = BranchProductAvailability.Status.OUT_OF_STOCK
                    av.save()

        return JsonResponse({"ok": True, "code": code})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({"error": f"Lỗi lưu kho: {str(e)}"}, status=500)

@require_http_methods(["GET"])
@branch_api
def branch_purchase_history(request):
    branch = request.branch_membership.branch
    logs = PurchaseLog.objects.filter(branch=branch).order_by('-created_at')[:100]
    
    data = []
    for log in logs:
        data.append({
            "code": log.code,
            "note": log.note,
            "total_amount": float(log.total_amount),
            "details": log.details,
            "created_at": log.created_at.isoformat()
        })
    return JsonResponse({"history": data})

# ================= LỊCH SỬ ĐƠN HÀNG CHI NHÁNH =================
@require_http_methods(["GET"])
@branch_api
def branch_order_history(request):
    branch = request.branch_membership.branch
    
    delivery_orders = Order.objects.filter(branch=branch).prefetch_related('items')
    dine_in_orders = DineInOrder.objects.filter(branch=branch).prefetch_related('items')
    
    history_data = []
    
    for order in delivery_orders:
        order_items = []
        total_ingredients = {}
        total_cost = 0
        
        for item in order.items.all():
            item_ingredients = []
            if item.product:
                recipes = ProductIngredient.objects.filter(product=item.product)
                for recipe in recipes:
                    deducted = float(recipe.quantity_per_portion * item.quantity)
                    item_ingredients.append({"name": recipe.ingredient_name, "quantity": deducted, "unit": recipe.unit})
                    
                    key = f"{recipe.ingredient_name}_{recipe.unit}"
                    if key not in total_ingredients:
                        total_ingredients[key] = {"name": recipe.ingredient_name, "unit": recipe.unit, "total": 0}
                    total_ingredients[key]["total"] += deducted
                    
                    ing = Ingredient.objects.filter(branch=branch, name__iexact=recipe.ingredient_name).first()
                    if ing:
                        total_cost += deducted * float(ing.unit_price)
                        
            order_items.append({"name": item.product_name, "quantity": item.quantity, "ingredients": item_ingredients})
            
        history_data.append({
            "code": order.code, "type": "Giao hàng", "created_at": order.created_at.isoformat(),
            "status": order.get_status_display(), "items": order_items,
            "total_ingredients": list(total_ingredients.values()),
            "total_cost": total_cost,
            "revenue": float(order.total)
        })
        
    for order in dine_in_orders:
        order_items = []
        total_ingredients = {}
        total_cost = 0
        
        for item in order.items.all():
            item_ingredients = []
            if item.product:
                recipes = ProductIngredient.objects.filter(product=item.product)
                for recipe in recipes:
                    deducted = float(recipe.quantity_per_portion * item.quantity)
                    item_ingredients.append({"name": recipe.ingredient_name, "quantity": deducted, "unit": recipe.unit})
                    
                    key = f"{recipe.ingredient_name}_{recipe.unit}"
                    if key not in total_ingredients:
                        total_ingredients[key] = {"name": recipe.ingredient_name, "unit": recipe.unit, "total": 0}
                    total_ingredients[key]["total"] += deducted
                    
                    ing = Ingredient.objects.filter(branch=branch, name__iexact=recipe.ingredient_name).first()
                    if ing:
                        total_cost += deducted * float(ing.unit_price)
                        
            order_items.append({"name": item.product_name, "quantity": item.quantity, "ingredients": item_ingredients})
            
        table_num = ''.join(filter(str.isdigit, order.table.name))
        if not table_num:
            table_num = order.table.name 
            
        order_code = f"B{table_num}-{order.created_at.strftime('%Y%m%d')}-{order.id:04d}"

        history_data.append({
            "code": order_code, "type": "Tại bàn", "created_at": order.created_at.isoformat(),
            "status": order.get_status_display(), "items": order_items,
            "total_ingredients": list(total_ingredients.values()),
            "total_cost": total_cost,
            "revenue": float(order.total)
        })
        
    history_data.sort(key=lambda x: x["created_at"], reverse=True)
    return JsonResponse({"history": history_data[:50]})

# ================= QUẢN LÝ BÀN (NHÂN VIÊN) =================
@require_http_methods(["GET", "POST"])
@branch_api
def branch_table_list(request):
    branch = request.branch_membership.branch
    
    if request.method == "GET":
        tables = Table.objects.filter(branch=branch).order_by('name')
        return JsonResponse({
            "tables": [
                {
                    "id": t.id, "name": t.name, "qr_code": str(t.qr_code), 
                    "status": t.status, "status_label": t.get_status_display()
                } for t in tables
            ]
        })
        
    data, error = parse_json(request)
    if error: return error
    
    name = text_value(data, "name")
    if not name:
        return JsonResponse({"error": "Vui lòng nhập tên bàn."}, status=400)
        
    if Table.objects.filter(branch=branch, name=name).exists():
        return JsonResponse({"error": "Tên bàn này đã tồn tại trong chi nhánh."}, status=400)
        
    table = Table.objects.create(branch=branch, name=name)
    return JsonResponse({
        "id": table.id, "name": table.name, "qr_code": str(table.qr_code), 
        "status": table.status, "status_label": table.get_status_display()
    }, status=201)

@require_http_methods(["PATCH", "DELETE"])
@branch_api
def branch_table_detail(request, pk):
    branch = request.branch_membership.branch
    table = get_object_or_404(Table, pk=pk, branch=branch)
    
    if request.method == "DELETE":
        table.delete()
        return JsonResponse({"ok": True})
        
    data, error = parse_json(request)
    if error: return error
    
    if "name" in data: table.name = text_value(data, "name")
    if "status" in data: table.status = data["status"]
    table.save()
    return JsonResponse({"ok": True})


@require_POST
@branch_api
def branch_table_payment(request, pk):
    branch = request.branch_membership.branch
    data, error = parse_json(request)
    if error:
        return error

    payment_method = data.get("payment_method")
    if payment_method not in (
        DineInOrder.PaymentMethod.CASH,
        DineInOrder.PaymentMethod.QR,
    ):
        return JsonResponse({"error": "Vui lòng chọn phương thức thanh toán."}, status=400)

    if payment_method == DineInOrder.PaymentMethod.QR:
        config_error = checkout_configuration_error()
        if config_error:
            return JsonResponse({"error": config_error}, status=503)

    active_statuses = (
        DineInOrder.Status.PENDING,
        DineInOrder.Status.PREPARING,
        DineInOrder.Status.SERVED,
    )

    with transaction.atomic():
        table = get_object_or_404(
            Table.objects.select_for_update(),
            pk=pk,
            branch=branch,
        )
        orders = list(
            DineInOrder.objects.select_for_update()
            .filter(table=table, status__in=active_statuses)
            .order_by("pk")
        )
        if not orders:
            return JsonResponse(
                {"error": "Bàn này không còn đơn cần thanh toán."},
                status=409,
            )

        if (
            payment_method == DineInOrder.PaymentMethod.CASH
            and table.payment_transactions.filter(
                status=DineInPaymentTransaction.Status.PENDING
            ).exists()
        ):
            return JsonResponse(
                {"error": "Bàn đang có giao dịch QR chờ xác nhận. Vui lòng đợi kết quả thanh toán."},
                status=409,
            )

        amount = sum(order.total for order in orders)
        if amount <= 0:
            return JsonResponse(
                {"error": "Tổng tiền thanh toán phải lớn hơn 0."},
                status=400,
            )

        if payment_method == DineInOrder.PaymentMethod.CASH:
            paid_at = timezone.now()
            payment = DineInPaymentTransaction.objects.create(
                table=table,
                invoice_number=f"DIN-CASH-{table.pk}-{secrets.token_hex(4).upper()}",
                amount=amount,
                status=DineInPaymentTransaction.Status.PAID,
                paid_at=paid_at,
            )
            payment.orders.set(orders)
            for order in orders:
                order.status = DineInOrder.Status.COMPLETED
                order.payment_method = DineInOrder.PaymentMethod.CASH
                order.payment_status = DineInOrder.PaymentStatus.PAID
                order.updated_at = paid_at
            DineInOrder.objects.bulk_update(
                orders,
                ("status", "payment_method", "payment_status", "updated_at"),
            )
            table.status = Table.Status.EMPTY
            table.save(update_fields=("status",))
            return JsonResponse({
                "ok": True,
                "payment_status": "paid",
                "invoice_number": payment.invoice_number,
            })

        order_ids = {order.pk for order in orders}
        payment = (
            DineInPaymentTransaction.objects.select_for_update()
            .filter(table=table, status=DineInPaymentTransaction.Status.PENDING)
            .order_by("-created_at")
            .first()
        )
        if payment:
            existing_order_ids = set(payment.orders.values_list("pk", flat=True))
            if payment.amount != amount or existing_order_ids != order_ids:
                payment.status = DineInPaymentTransaction.Status.VOIDED
                payment.save(update_fields=("status",))
                payment = None

        if payment is None:
            payment = DineInPaymentTransaction.objects.create(
                table=table,
                invoice_number=f"DIN-{table.pk}-{secrets.token_hex(4).upper()}",
                amount=amount,
            )
            payment.orders.set(orders)

    checkout = build_checkout_data(
        table,
        payment,
        order_description=f"Thanh toan don tai ban {table.name}",
        customer_id=f"table-{table.pk}",
        return_route="sepay_dine_in_payment_return",
    )
    return JsonResponse({"checkout": checkout, "invoice_number": payment.invoice_number})


@require_http_methods(["GET"])
@branch_api
def branch_dine_in_payment_status(request, invoice_number):
    payment = get_object_or_404(
        DineInPaymentTransaction.objects.select_related("table"),
        invoice_number=invoice_number,
        table__branch=request.branch_membership.branch,
    )
    return JsonResponse(
        {
            "invoice_number": payment.invoice_number,
            "status": payment.status,
            "paid": payment.status == DineInPaymentTransaction.Status.PAID,
            "table_id": payment.table_id,
        }
    )

# ================= QUẢN LÝ ĐƠN GỌI MÓN TẠI BÀN (NHÂN VIÊN) =================
def dine_in_order_payload(order):
    return {
        "id": order.id,
        "table_name": order.table.name,
        "status": order.status,
        "status_label": order.get_status_display(),
        "payment_method": order.payment_method,
        "payment_method_label": order.get_payment_method_display() if order.payment_method else "",
        "payment_status": order.payment_status,
        "payment_status_label": order.get_payment_status_display(),
        "created_at": order.created_at.isoformat(),
        "total": order.total,
        "note": order.note,
        "items": [
            {
                "name": item.product_name, "quantity": item.quantity, 
                "unit_price": item.unit_price, "line_total": item.line_total, "note": item.note
            } for item in order.items.all()
        ]
    }

@require_http_methods(["GET"])
@branch_api
def branch_dine_in_orders(request):
    branch = request.branch_membership.branch
    orders = DineInOrder.objects.filter(branch=branch).select_related('table').prefetch_related('items')[:50]
    return JsonResponse({"orders": [dine_in_order_payload(o) for o in orders]})

@require_http_methods(["POST"])
@branch_api
def update_dine_in_order_status(request, pk):
    branch = request.branch_membership.branch
    order_ref = get_object_or_404(
        DineInOrder.objects.only("pk", "table_id"),
        pk=pk,
        branch=branch,
    )
    
    data, error = parse_json(request)
    if error: return error
    new_status = data.get("status")
    
    if new_status not in DineInOrder.Status.values:
        return JsonResponse({"error": "Trạng thái không hợp lệ."}, status=400)
    if new_status == DineInOrder.Status.COMPLETED:
        return JsonResponse(
            {"error": "Đơn chỉ được hoàn thành sau khi xác nhận thanh toán."},
            status=400,
        )
    with transaction.atomic():
        table = Table.objects.select_for_update().get(pk=order_ref.table_id)
        order = DineInOrder.objects.select_for_update().get(pk=order_ref.pk, branch=branch)
        if order.status in (DineInOrder.Status.COMPLETED, DineInOrder.Status.CANCELLED):
            return JsonResponse({"error": "Đơn này đã kết thúc."}, status=409)
        if (
            new_status == DineInOrder.Status.CANCELLED
            and order.payment_transactions.filter(
                status=DineInPaymentTransaction.Status.PENDING
            ).exists()
        ):
            return JsonResponse(
                {"error": "Đơn đang nằm trong giao dịch QR chờ xác nhận."},
                status=409,
            )
        old_status = order.status
        order.status = new_status
        
        if old_status == DineInOrder.Status.PENDING and new_status == DineInOrder.Status.PREPARING:
            for item in order.items.all():
                if not item.product: continue
                recipes = ProductIngredient.objects.filter(product=item.product)
                for recipe in recipes:
                    ing = Ingredient.objects.select_for_update().filter(
                        branch=branch, name__iexact=recipe.ingredient_name
                    ).first()
                    if ing:
                        total_deduct = recipe.quantity_per_portion * item.quantity
                        ing.quantity = max(0, ing.quantity - total_deduct)
                        ing.save()

        order.save()
        if new_status == DineInOrder.Status.CANCELLED:
            has_open_orders = DineInOrder.objects.filter(
                table=table,
                status__in=[
                    DineInOrder.Status.PENDING,
                    DineInOrder.Status.PREPARING,
                    DineInOrder.Status.SERVED,
                ],
            ).exists()
            table.status = Table.Status.OCCUPIED if has_open_orders else Table.Status.EMPTY
            table.save(update_fields=("status",))
        elif new_status in (
            DineInOrder.Status.PENDING,
            DineInOrder.Status.PREPARING,
            DineInOrder.Status.SERVED,
        ) and table.status != Table.Status.OCCUPIED:
            table.status = Table.Status.OCCUPIED
            table.save(update_fields=("status",))
    return JsonResponse({"ok": True})

# ================= DÀNH CHO KHÁCH HÀNG QUÉT MÃ QR =================
@require_http_methods(["GET"])
def public_table_info(request, qr_code):
    table = get_object_or_404(Table, qr_code=qr_code)
    return JsonResponse({
        "table_id": table.id, "table_name": table.name, 
        "branch_name": table.branch.name, "status": table.status
    })

@csrf_exempt
@require_http_methods(["POST"])
def public_create_dine_in_order(request):
    data, error = parse_json(request)
    if error: return error
    
    qr_code = data.get("qr_code")
    note = data.get("note", "")
    items_data = data.get("items", [])
    
    if not qr_code or not items_data:
        return JsonResponse({"error": "Thiếu thông tin bàn hoặc món ăn."}, status=400)
        
    table = get_object_or_404(Table, qr_code=qr_code)

    with transaction.atomic():
        table = Table.objects.select_for_update().get(pk=table.pk)
        if table.status != Table.Status.OCCUPIED:
            table.status = Table.Status.OCCUPIED
            table.save(update_fields=("status",))
        order = DineInOrder.objects.create(branch=table.branch, table=table, note=note, total=0)
        total = 0
        for item in items_data:
            product = get_object_or_404(Product, code=item.get("product_code"))
            qty = int(item.get("quantity", 1))
            DineInOrderItem.objects.create(
                order=order, product=product, product_name=product.name,
                unit_price=product.price, quantity=qty, note=item.get("note", "")
            )
            total += product.price * qty
        order.total = total
        order.save()
    return JsonResponse({"ok": True, "order_id": order.id})

# ================= QUẢN LÝ THỰC ĐƠN (ADMIN TỔNG) =================
@login_required
@require_http_methods(["GET", "POST"])
def branch_product_update(request, code):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Chỉ quản trị viên tổng mới có quyền sửa món ăn."}, status=403)
        
    product = get_object_or_404(Product, code=code)
    
    if request.method == "GET":
        recipes = ProductIngredient.objects.filter(product=product)
        return JsonResponse({
            "code": product.code, 
            "name": product.name, 
            "category": product.category,
            "price": product.price,
            "description": product.description,
            "is_active": product.is_active,
            # [CHANGE] Ưu tiên image_url, fallback image file cũ
            "image_url": product.display_image_url,
            "recipes": [{"name": r.ingredient_name, "qty": float(r.quantity_per_portion), "unit": r.unit} for r in recipes]
        })
        
    try:
        name = request.POST.get("name", "").strip()
        category = request.POST.get("category", "").strip()
        price = request.POST.get("price")
        description = request.POST.get("description", "").strip()
        if price is not None:
            try:
                price = int(price)
            except (TypeError, ValueError):
                return JsonResponse({"error": "Giá món ăn không hợp lệ."}, status=400)
            if price < 0:
                return JsonResponse({"error": "Giá món ăn không được âm."}, status=400)
        if name: 
            product.name = name
        if category:
            product.category = category
        if price is not None:
            product.price = price
        if "description" in request.POST:
            product.description = description
        # [CHANGE] Nhận link Drive/URL từ form
        if 'image_url' in request.POST:
            product.image_url = normalize_drive_url(request.POST.get("image_url", ""))
        # Giữ fallback upload file cũ (nếu client cũ vẫn gửi)
        if 'image' in request.FILES: 
            product.image = request.FILES['image']
            
        product.save()
        return JsonResponse({
            "ok": True,
            "name": product.name,
            "category": product.category,
            "price": product.price,
            "description": product.description,
            "is_active": product.is_active,
            # [CHANGE] Trả về URL ưu tiên
            "image_url": product.display_image_url,
        })
    except Exception as e:
        return JsonResponse({"error": f"Lỗi lưu thông tin: {str(e)}"}, status=500)

@login_required
@require_http_methods(["POST"])
def branch_product_recipe_update(request, code):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Chỉ quản trị viên tổng mới có quyền sửa công thức."}, status=403)
        
    product = get_object_or_404(Product, code=code)
    data, error = parse_json(request)
    if error: return error
    recipes_data = data.get("recipes", [])
    
    try:
        with transaction.atomic():
            ProductIngredient.objects.filter(product=product).delete()
            for r in recipes_data:
                name = r.get("name", "").strip()
                qty = float(r.get("qty", 0))
                unit = r.get("unit", "").strip()
                if name and qty > 0 and unit:
                    ProductIngredient.objects.create(product=product, ingredient_name=name, quantity_per_portion=qty, unit=unit)
        return JsonResponse({"ok": True})
    except Exception as e:
        return JsonResponse({"error": f"Lỗi lưu công thức: {str(e)}"}, status=500)
    
@login_required
@require_http_methods(["POST"])
def admin_product_create(request):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Chỉ quản trị viên tổng mới có quyền thêm món."}, status=403)
    
    try:
        name = request.POST.get("name", "").strip()
        category = request.POST.get("category", "").strip()
        price = request.POST.get("price", "0")
        description = request.POST.get("description", "").strip()
        recipes_json = request.POST.get("recipes", "[]")
        # [CHANGE] Nhận link Drive/URL từ form
        image_url = normalize_drive_url(request.POST.get("image_url", ""))
        
        if not name or not category:
            return JsonResponse({"error": "Vui lòng nhập tên và danh mục món ăn."}, status=400)
        try:
            price = int(price)
        except (TypeError, ValueError):
            return JsonResponse({"error": "Giá món ăn không hợp lệ."}, status=400)
        if price < 0:
            return JsonResponse({"error": "Giá món ăn không được âm."}, status=400)
            
        import random
        while True:
            new_code = f"d{random.randint(100, 999)}"
            if not Product.objects.filter(code=new_code).exists():
                break

        product = Product.objects.create(
            code=new_code,
            name=name,
            category=category,
            price=price,
            description=description,
            is_active=True,
            # [CHANGE] Lưu link ảnh
            image_url=image_url,
        )
        
        # Giữ fallback upload file cũ
        if 'image' in request.FILES:
            product.image = request.FILES['image']
            product.save()

        import json
        recipes = json.loads(recipes_json)
        for r in recipes:
            ing_name = r.get("name", "").strip()
            qty = float(r.get("qty", 0))
            unit = r.get("unit", "").strip()
            if ing_name and qty > 0 and unit:
                ProductIngredient.objects.create(
                    product=product, 
                    ingredient_name=ing_name, 
                    quantity_per_portion=qty, 
                    unit=unit
                )
                
        return JsonResponse({"ok": True})
    except Exception as e:
        return JsonResponse({"error": f"Lỗi tạo món: {str(e)}"}, status=500)

# ================= GOGODUK & NOMINATIM PROXY API =================
GOGODUK_BASE = "https://api.gogoduk.com"

@require_http_methods(["GET"])
def gogoduk_proxy_suggest(request):
    input_text = request.GET.get("input", "").strip()
    if len(input_text) < 2: return JsonResponse({"predictions": []})
    params = {"input": input_text, "lang": "vi", "country": "VN"}
    try:
        r = requests.get(f"{GOGODUK_BASE}/v1/suggest", params=params, headers={"X-API-Key": settings.GOGODUK_API_KEY}, timeout=5)
        return JsonResponse(r.json(), status=r.status_code)
    except requests.RequestException as e:
        return JsonResponse({"error": str(e)}, status=502)

@require_http_methods(["GET"])
def gogoduk_proxy_resolve(request):
    place_id = request.GET.get("id", "").strip()
    if not place_id: return JsonResponse({"error": "Thiếu placeId"}, status=400)
    try:
        r = requests.get(f"{GOGODUK_BASE}/v1/place/resolve", params={"id": place_id, "lang": "vi"}, headers={"X-API-Key": settings.GOGODUK_API_KEY}, timeout=5)
        return JsonResponse(r.json(), status=r.status_code)
    except requests.RequestException as e:
        return JsonResponse({"error": str(e)}, status=502)

@require_http_methods(["GET"])
def nominatim_proxy_reverse(request):
    lat = request.GET.get("lat")
    lon = request.GET.get("lon")
    if not lat or not lon: return JsonResponse({"error": "Thiếu tọa độ"}, status=400)
    try:
        r = requests.get("https://nominatim.openstreetmap.org/reverse", params={"lat": lat, "lon": lon, "format": "json", "accept-language": "vi", "addressdetails": 1}, headers={'User-Agent': 'MieuQuanApp/1.0 (admin@mieuquan.vn)'}, timeout=5)
        return JsonResponse(r.json(), status=r.status_code)
    except requests.RequestException as e:
        return JsonResponse({"error": str(e)}, status=502)
    
@login_required
@require_http_methods(["GET"])
def admin_all_ingredients(request):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Chỉ quản trị viên tổng mới có quyền xem."}, status=403)
        
    ingredients = Ingredient.objects.all().values('name', 'unit').distinct().order_by('name')
    return JsonResponse({"ingredients": list(ingredients)})


@require_POST
@customer_api
def start_sepay_payment(request, code):
    order = get_object_or_404(
        Order.objects.filter(customer=request.user),
        code=code,
    )
    if order.payment_method != Order.PaymentMethod.BANK_TRANSFER:
        return JsonResponse({"error": "Đơn này không dùng thanh toán QR."}, status=400)
    if order.payment_status == Order.PaymentStatus.PAID:
        return JsonResponse({"error": "Đơn hàng đã được thanh toán."}, status=409)
    if order.total <= 0:
        return JsonResponse({"error": "Số tiền thanh toán phải lớn hơn 0."}, status=400)
    config_error = checkout_configuration_error()
    if config_error:
        return JsonResponse({"error": config_error}, status=503)

    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.payment_status == Order.PaymentStatus.PAID:
            return JsonResponse({"error": "Đơn hàng đã được thanh toán."}, status=409)
        payment = (
            order.payment_transactions.filter(status=PaymentTransaction.Status.PENDING)
            .order_by("-created_at")
            .first()
        )
        if payment is None:
            payment = PaymentTransaction.objects.create(
                order=order,
                invoice_number=f"{order.code}-P{secrets.token_hex(3).upper()}",
                amount=order.total,
            )

    return JsonResponse(
        {
            "checkout": build_checkout_data(order, payment),
            "order_code": order.code,
        }
    )


@csrf_exempt
@require_POST
def sepay_ipn(request):
    if not valid_ipn_secret(request.headers.get("X-Secret-Key", "")):
        return JsonResponse({"error": "IPN authentication failed."}, status=401)
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid JSON payload."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Invalid IPN payload."}, status=400)

    notification_type = payload.get("notification_type")
    order_data = payload.get("order")
    if not isinstance(order_data, dict):
        return JsonResponse({"error": "Missing order data."}, status=400)
    invoice_number = str(order_data.get("order_invoice_number", ""))
    if not invoice_number:
        return JsonResponse({"error": "Missing invoice number."}, status=400)

    payment_pk = PaymentTransaction.objects.filter(
        invoice_number=invoice_number
    ).values_list("pk", flat=True).first()
    dine_in_table_id = None
    if payment_pk is None:
        dine_in_table_id = DineInPaymentTransaction.objects.filter(
            invoice_number=invoice_number
        ).values_list("table_id", flat=True).first()
    if payment_pk is None and dine_in_table_id is None:
        return JsonResponse({"error": "Payment not found."}, status=404)

    with transaction.atomic():
        if payment_pk is not None:
            payment = (
                PaymentTransaction.objects.select_for_update()
                .select_related("order")
                .filter(pk=payment_pk)
                .first()
            )
            dine_in_payment = None
        else:
            Table.objects.select_for_update().get(pk=dine_in_table_id)
            payment = None
            dine_in_payment = (
                DineInPaymentTransaction.objects.select_for_update()
                .select_related("table")
                .filter(invoice_number=invoice_number)
                .first()
            )
        if payment is None and dine_in_payment is None:
            return JsonResponse({"error": "Payment not found."}, status=404)

        if notification_type == "ORDER_PAID":
            amount = payment.amount if payment else dine_in_payment.amount
            try:
                received_amount = Decimal(str(order_data.get("order_amount", "")))
            except (InvalidOperation, TypeError, ValueError):
                return JsonResponse({"error": "Invalid payment amount."}, status=400)
            if (
                received_amount != Decimal(amount)
                or order_data.get("order_currency") != "VND"
            ):
                return JsonResponse({"error": "Payment amount or currency mismatch."}, status=400)

            transaction_data = payload.get("transaction")
            transaction_id = ""
            if isinstance(transaction_data, dict):
                transaction_id = str(transaction_data.get("transaction_id", ""))[:128]
            provider_order_id = str(order_data.get("id", ""))[:128]
            paid_at = timezone.now()

            if payment is not None:
                payment.status = PaymentTransaction.Status.PAID
                payment.provider_order_id = provider_order_id
                payment.provider_transaction_id = transaction_id
                payment.paid_at = payment.paid_at or paid_at
                payment.save(
                    update_fields=(
                        "status",
                        "provider_order_id",
                        "provider_transaction_id",
                        "paid_at",
                    )
                )
                if payment.order.payment_status != Order.PaymentStatus.PAID:
                    payment.order.payment_status = Order.PaymentStatus.PAID
                    payment.order.save(update_fields=("payment_status",))
            else:
                dine_in_payment.status = DineInPaymentTransaction.Status.PAID
                dine_in_payment.provider_order_id = provider_order_id
                dine_in_payment.provider_transaction_id = transaction_id
                dine_in_payment.paid_at = dine_in_payment.paid_at or paid_at
                dine_in_payment.save(
                    update_fields=(
                        "status",
                        "provider_order_id",
                        "provider_transaction_id",
                        "paid_at",
                    )
                )
                orders = list(
                    dine_in_payment.orders.select_for_update()
                    .exclude(status=DineInOrder.Status.CANCELLED)
                    .order_by("pk")
                )
                for dine_in_order in orders:
                    dine_in_order.status = DineInOrder.Status.COMPLETED
                    dine_in_order.payment_method = DineInOrder.PaymentMethod.QR
                    dine_in_order.payment_status = DineInOrder.PaymentStatus.PAID
                    dine_in_order.updated_at = paid_at
                DineInOrder.objects.bulk_update(
                    orders,
                    ("status", "payment_method", "payment_status", "updated_at"),
                )
                table = Table.objects.select_for_update().get(
                    pk=dine_in_payment.table_id
                )
                has_open_orders = DineInOrder.objects.filter(
                    table=table,
                    status__in=(
                        DineInOrder.Status.PENDING,
                        DineInOrder.Status.PREPARING,
                        DineInOrder.Status.SERVED,
                    ),
                ).exists()
                table.status = Table.Status.OCCUPIED if has_open_orders else Table.Status.EMPTY
                table.save(update_fields=("status",))
        elif notification_type == "TRANSACTION_VOID":
            if payment is not None and payment.status == PaymentTransaction.Status.PENDING:
                payment.status = PaymentTransaction.Status.VOIDED
                payment.save(update_fields=("status",))
            elif (
                dine_in_payment is not None
                and dine_in_payment.status == DineInPaymentTransaction.Status.PENDING
            ):
                dine_in_payment.status = DineInPaymentTransaction.Status.VOIDED
                dine_in_payment.save(update_fields=("status",))

    return JsonResponse({"success": True}, status=200)


@require_http_methods(["GET"])
def sepay_payment_return(request, result, invoice_number):
    if result not in {"success", "error", "cancel"}:
        return JsonResponse({"error": "Invalid payment result."}, status=400)
    payment = get_object_or_404(
        PaymentTransaction.objects.select_related("order"),
        invoice_number=invoice_number,
    )
    if result in {"error", "cancel"} and payment.status == PaymentTransaction.Status.PENDING:
        payment.status = PaymentTransaction.Status.VOIDED
        payment.save(update_fields=("status",))

    destination = "/?" + urlencode(
        {"payment_result": result, "order_code": payment.order.code}
    ) + "#orders"
    return HttpResponseRedirect(destination)


@require_http_methods(["GET"])
def sepay_dine_in_payment_return(request, result, invoice_number):
    if result not in {"success", "error", "cancel"}:
        return JsonResponse({"error": "Invalid payment result."}, status=400)
    with transaction.atomic():
        payment = get_object_or_404(
            DineInPaymentTransaction.objects.select_for_update(),
            invoice_number=invoice_number,
        )
        if result in {"error", "cancel"} and payment.status == DineInPaymentTransaction.Status.PENDING:
            payment.status = DineInPaymentTransaction.Status.VOIDED
            payment.save(update_fields=("status",))

    destination = reverse("branch_admin_dashboard") + "?" + urlencode(
        {
            "dine_in_payment_result": result,
            "payment_invoice": payment.invoice_number,
            "table_id": payment.table_id,
        }
    )
    return HttpResponseRedirect(destination)
@require_http_methods(["GET", "POST"])
@branch_api
def branch_product_availability(request):
    branch = request.branch_membership.branch

    if request.method == "GET":
        products = Product.objects.filter(is_active=True)
        avail_map = {
            av.product_id: av.status 
            for av in BranchProductAvailability.objects.filter(branch=branch)
        }
        
        recipes = ProductIngredient.objects.filter(product__in=products)
        recipe_map = {}
        for r in recipes:
            if r.product_id not in recipe_map:
                recipe_map[r.product_id] = []
            recipe_map[r.product_id].append({
                "name": r.ingredient_name,
                "qty": float(r.quantity_per_portion),
                "unit": r.unit
            })
        
        data = []
        for p in products:
            data.append({
                "id": p.code,
                "name": p.name,
                "category": p.category,
                "price": p.price,
                # [CHANGE] Ưu tiên image_url, fallback image file cũ
                "image_url": p.display_image_url,
                "status": avail_map.get(p.code, BranchProductAvailability.Status.AVAILABLE),
                "ingredients": recipe_map.get(p.code, [])
            })
        return JsonResponse({"products": data})

    # POST: Cập nhật trạng thái (giữ nguyên)
    data, error = parse_json(request)
    if error: return error
    
    product_code = data.get("product_code")
    new_status = data.get("status")
    
    if new_status not in BranchProductAvailability.Status.values:
        return JsonResponse({"error": "Trạng thái không hợp lệ."}, status=400)
        
    product = get_object_or_404(Product, code=product_code, is_active=True)
    
    av, created = BranchProductAvailability.objects.get_or_create(
        branch=branch, product=product,
        defaults={"status": new_status}
    )
    if not created:
        av.status = new_status
        av.save()
        
    return JsonResponse({"ok": True, "status": av.status})
