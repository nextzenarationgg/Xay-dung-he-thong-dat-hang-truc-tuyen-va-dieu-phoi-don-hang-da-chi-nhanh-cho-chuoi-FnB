import json
import logging
import re
import os
import secrets
import requests
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps
from urllib.parse import urlencode

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.views.decorators.http import require_http_methods, require_POST
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required

from accounts.models import BranchMembership, User, EmployeeSalary, EmployeePayroll
from branches.models import Branch, Ingredient, PurchaseLog
from orders.services.dispatch import (
    ACTIVE_STATUSES,
    branch_order_eligibility,
    deduct_ingredients_for_items,
    deduct_ingredients_for_needs,
    format_ingredient_shortage,
    ingredient_needs_from_quantities,
    ingredient_shortage_for_needs,
    is_valid_vn_coords,
    product_branch_availability,
    product_serviceable_somewhere,
    refresh_branch_product_availability,
    restock_ingredients_for_items,
    restock_ingredients_for_needs,
    select_best_branch,
)
from .models import (
    Cart, CartItem, DispatchLog, Order, OrderItem, OrderReview, Product, ProductIngredient,
    Table, DineInOrder, DineInOrderItem, PaymentTransaction,
    DineInPaymentTransaction,BranchProductAvailability,
)
from datetime import date, timedelta
from .sepay import build_checkout_data, checkout_configuration_error, valid_ipn_secret

DELIVERY_FEE = 15000
MAX_MONEY = Decimal("999999999999")
MAX_NOTE_LENGTH = 500
MAX_DINE_IN_ITEMS = 50
MAX_DELIVERING_ORDERS_PER_SHIPPER = 3
DINE_IN_OPEN_STATUSES = (
    DineInOrder.Status.PENDING,
    DineInOrder.Status.PREPARING,
    DineInOrder.Status.SERVED,
)
logger = logging.getLogger(__name__)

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
        if request.user.role not in ("branch_admin", "branch_staff", "delivery"):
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

def branch_roles(*roles):
    """Giới hạn endpoint chi nhánh theo vai trò (đặt bên trong @branch_api)."""
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.user.role not in roles:
                return JsonResponse(
                    {"error": "Bạn không có quyền thực hiện thao tác này."},
                    status=403,
                )
            return view(request, *args, **kwargs)
        return wrapped
    return decorator

def parse_non_negative_decimal(value, max_value=MAX_MONEY):
    """Chuyển value thành Decimal hữu hạn không âm; trả None nếu không hợp lệ."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        raw = str(value)
    elif isinstance(value, str):
        raw = value.strip()
    else:
        return None
    if not raw:
        return None
    try:
        number = Decimal(raw)
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not number.is_finite() or number < 0:
        return None
    if max_value is not None and number > max_value:
        return None
    return number

def parse_non_negative_int(value, max_value=MAX_MONEY):
    number = parse_non_negative_decimal(value, max_value=max_value)
    if number is None or number != number.to_integral_value():
        return None
    return int(number)

def parse_positive_decimal(value, max_value=Decimal("99999999")):
    number = parse_non_negative_decimal(value, max_value=max_value)
    if number is None or number <= 0:
        return None
    return number

def parse_positive_int(value, max_value=1000000):
    number = parse_non_negative_int(value, max_value=max_value)
    if number is None or number <= 0:
        return None
    return number

def parse_id(value):
    return parse_positive_int(value, max_value=2147483647)

def parse_period_month(value):
    """Chuẩn hóa chuỗi YYYY-MM thành ngày mùng 1 đầu tháng; trả None nếu sai."""
    if not isinstance(value, str):
        return None
    parts = value.strip().split("-")
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        return None
    year, month = int(parts[0]), int(parts[1])
    if year < 2000 or year > 2100 or month < 1 or month > 12:
        return None
    return date(year, month, 1)

def clean_note(value, field="note", max_length=MAX_NOTE_LENGTH):
    """Trả (giá trị sau khi strip, lỗi). None được coi là rỗng."""
    if value is None:
        return "", None
    if not isinstance(value, str):
        return None, JsonResponse({"error": f"{field} không hợp lệ."}, status=400)
    value = value.strip()
    if len(value) > max_length:
        return None, JsonResponse(
            {"error": f"{field} tối đa {max_length} ký tự."}, status=400
        )
    return value, None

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

def _available_branch_count(branch_statuses):
    return sum(
        1 for status in branch_statuses.values()
        if status != BranchProductAvailability.Status.OUT_OF_STOCK
    )


@require_http_methods(["GET"])
def product_list(request):
    products = list(Product.objects.filter(is_active=True).order_by("code"))
    total_branches, availability = product_branch_availability(products)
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
                    "available_branches": _available_branch_count(availability.get(product.code, {})),
                    "total_branches": total_branches,
                    "availability": {
                        str(branch_id): status
                        for branch_id, status in availability.get(product.code, {}).items()
                    },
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
        for branch in Branch.objects.filter(is_active=True):
            refresh_branch_product_availability(branch)
        return JsonResponse({"ok": True, "code": product.code, "is_active": product.is_active})

    products = list(Product.objects.all().order_by("code"))
    total_branches, availability = product_branch_availability(products)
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
                "available_branches": _available_branch_count(availability.get(product.code, {}))
                if product.is_active else 0,
                "total_branches": total_branches,
                "availability": {
                    str(branch_id): status
                    for branch_id, status in availability.get(product.code, {}).items()
                },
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
        "branch_id": order.branch_id,
        "branch_name": order.branch.name if order.branch_id else None,
        "accepted_at": order.accepted_at.isoformat() if order.accepted_at else None,
        "delivery_lat": float(order.delivery_lat) if order.delivery_lat is not None else None,
        "delivery_lng": float(order.delivery_lng) if order.delivery_lng is not None else None,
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
    if request.user.role == "delivery":
        # Shipper thấy các đơn Sẵn sàng giao chưa có ai nhận của chi nhánh mình
        # (để tự bấm nhận) và các đơn đã do chính mình nhận/giao xong.
        orders = orders.filter(branch=branch).filter(
            Q(status=Order.Status.READY, shipper__isnull=True)
            | Q(shipper=request.user)
        )
    branch_load = Order.objects.filter(
        branch=branch, status__in=ACTIVE_STATUSES,
    ).count()
    branch_capacity = branch.max_capacity or 0
    return JsonResponse(
        {
            "branch": {
                "id": branch.pk,
                "name": branch.name,
                "address": branch.address,
                "phone": branch.phone,
                "is_accepting_orders": branch.is_accepting_orders,
                "max_capacity": branch_capacity,
                "active_orders": branch_load,
                "is_overloaded": branch_capacity <= 0 or branch_load >= branch_capacity,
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
@branch_roles("branch_admin", "branch_staff")
def claim_branch_order(request, code):
    branch = request.branch_membership.branch
    now = timezone.now()
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(code=code).first()
        if not order:
            return JsonResponse({"error": "Đơn hàng không tồn tại."}, status=404)
        if order.branch_id and order.branch_id != branch.id:
            return JsonResponse({"error": "Đơn đã được chi nhánh khác nhận."}, status=409)
        if (
            order.payment_method == Order.PaymentMethod.BANK_TRANSFER
            and order.payment_status != Order.PaymentStatus.PAID
        ):
            return JsonResponse(
                {"error": "Đơn thanh toán QR chưa được xác nhận, chưa thể nhận đơn."},
                status=409,
            )
        if order.status != Order.Status.PENDING:
            return JsonResponse({"error": "Đơn không còn chờ tiếp nhận."}, status=409)

        # Khóa chi nhánh và kiểm tra lại toàn bộ điều kiện nhận đơn (trạng thái,
        # công suất, bán kính, nguyên liệu, món tắt) ngay trong transaction.
        locked_branch = Branch.objects.select_for_update().get(pk=branch.pk)
        eligible, reason = branch_order_eligibility(locked_branch, order)
        if not eligible:
            return JsonResponse({"error": reason}, status=409)

        shortages = deduct_ingredients_for_items(locked_branch, order.items.all())
        if shortages:
            return JsonResponse(
                {
                    "error": "Chi nhánh không đủ nguyên liệu để chế biến đơn hàng: "
                    + format_ingredient_shortage(shortages) + "."
                },
                status=409,
            )

        order.branch = locked_branch
        order.accepted_by = request.user
        order.accepted_at = now
        order.status = Order.Status.CONFIRMED
        order.save(update_fields=("branch", "accepted_by", "accepted_at", "status"))

        # Đồng bộ trạng thái món theo tồn kho sau khi trừ (off/low/on).
        refresh_branch_product_availability(locked_branch)

    order = Order.objects.select_related("branch", "shipper").prefetch_related("items").get(code=code)
    return JsonResponse({"order": order_payload(order)})

@require_http_methods(["POST"])
@branch_api
@branch_roles("delivery")
def claim_delivery_order(request, code):
    """Shipper tự nhận một đơn Sẵn sàng giao của chi nhánh mình."""
    branch = request.branch_membership.branch
    with transaction.atomic():
        order = (
            Order.objects.select_for_update()
            .filter(code=code, branch=branch)
            .first()
        )
        if order is None:
            return JsonResponse(
                {"error": "Đơn không thuộc chi nhánh này hoặc không tồn tại."},
                status=404,
            )
        if order.shipper_id is not None:
            if order.shipper_id == request.user.id:
                return JsonResponse(
                    {"error": "Bạn đã nhận đơn này rồi."}, status=409,
                )
            return JsonResponse(
                {"error": "Đơn đã được shipper khác nhận."}, status=409,
            )
        if order.status != Order.Status.READY:
            return JsonResponse(
                {"error": "Đơn không còn sẵn sàng để nhận."}, status=409,
            )
        if (
            order.payment_method == Order.PaymentMethod.BANK_TRANSFER
            and order.payment_status != Order.PaymentStatus.PAID
        ):
            return JsonResponse(
                {"error": "Đơn thanh toán QR chưa được xác nhận thanh toán."},
                status=409,
            )
        delivering_count = Order.objects.filter(
            shipper=request.user, status=Order.Status.DELIVERING,
        ).count()
        if delivering_count >= MAX_DELIVERING_ORDERS_PER_SHIPPER:
            return JsonResponse(
                {
                    "error": (
                        f"Bạn đang giao tối đa {MAX_DELIVERING_ORDERS_PER_SHIPPER} đơn cùng lúc. "
                        "Vui lòng hoàn tất bớt đơn trước khi nhận thêm."
                    )
                },
                status=409,
            )
        order.shipper = request.user
        order.status = Order.Status.DELIVERING
        order.save(update_fields=("shipper", "status"))
    order = Order.objects.select_related("branch", "shipper").prefetch_related("items").get(pk=order.pk)
    return JsonResponse({"order": order_payload(order)})

@require_http_methods(["POST"])
@branch_api
def update_branch_order_status(request, code):
    data, error = parse_json(request)
    if error:
        return error
    role = request.user.role
    if role not in ("branch_admin", "branch_staff", "delivery"):
        return JsonResponse({"error": "Bạn không có quyền cập nhật trạng thái đơn."}, status=403)
    next_status = text_value(data, "status")
    if role == "delivery":
        # Shipper chỉ được xác nhận hoàn tất đơn đang giao của chính mình.
        active_transitions = {
            Order.Status.DELIVERING: Order.Status.COMPLETED,
        }
    else:
        # Khi shipper đã nhận đơn, nhân viên chi nhánh không đổi trạng thái nữa;
        # chỉ shipper được xác nhận hoàn tất trong mục Giao hàng.
        active_transitions = {
            Order.Status.CONFIRMED: Order.Status.PREPARING,
            Order.Status.PREPARING: Order.Status.READY,
        }
    if next_status not in active_transitions.values():
        if next_status == Order.Status.COMPLETED and role != "delivery":
            existing = Order.objects.filter(code=code, branch=request.branch_membership.branch).first()
            if existing is not None and existing.shipper_id is None:
                return JsonResponse(
                    {
                        "error": (
                            "Đơn chưa có shipper nhận — chỉ shipper được xác nhận "
                            "hoàn tất sau khi nhận giao hàng trong mục Giao hàng."
                        )
                    },
                    status=403,
                )
            return JsonResponse(
                {"error": "Đơn đã có shipper nhận — chỉ shipper được xác nhận hoàn tất trong mục Giao hàng."},
                status=403,
            )
        return JsonResponse({"error": "Trạng thái tiếp theo không hợp lệ."}, status=400)

    branch = request.branch_membership.branch
    current_status = next(
        status for status, target in active_transitions.items() if target == next_status
    )
    with transaction.atomic():
        order_filter = Order.objects.select_for_update().filter(
            code=code,
            branch=branch,
            status=current_status,
        )
        if next_status == Order.Status.COMPLETED:
            order_filter = order_filter.filter(shipper__isnull=False)
            if role == "delivery":
                order_filter = order_filter.filter(shipper=request.user)
        order = order_filter.first()
        if order is None:
            return JsonResponse(
                {"error": "Đơn không thuộc chi nhánh này hoặc trạng thái đã thay đổi."},
                status=409,
            )
        if (
            order.payment_method == Order.PaymentMethod.BANK_TRANSFER
            and order.payment_status != Order.PaymentStatus.PAID
        ):
            return JsonResponse(
                {"error": "Đơn thanh toán QR chưa được xác nhận thanh toán."},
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
@branch_roles("branch_admin", "branch_staff")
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
    cart, _ = Cart.objects.get_or_create(customer=request.user)

    if request.method == "DELETE":
        # Cho phép xóa cả món đã ngừng bán khỏi giỏ hàng.
        CartItem.objects.filter(cart=cart, product_id=product_code).delete()
        return JsonResponse(cart_payload(cart))

    product = Product.objects.filter(code=product_code, is_active=True).first()
    if product is None:
        return JsonResponse({"error": "Món ăn không tồn tại hoặc hiện không được bán."}, status=404)
    if not product_serviceable_somewhere(product):
        return JsonResponse(
            {"error": "Món này hiện đã hết ở tất cả chi nhánh, chưa thể thêm vào giỏ."},
            status=409,
        )

    data, error = parse_json(request)
    if error:
        return error
    raw_quantity = data.get("quantity", 1)
    quantity = parse_positive_int(raw_quantity, max_value=20)
    if quantity is None:
        return JsonResponse({"error": "Mỗi món chỉ được đặt từ 1 đến 20 phần."}, status=400)
    note = ""
    if "note" in data:
        note, error = clean_note(data.get("note"), field="Ghi chú món ăn")
        if error:
            return error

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
        unavailable_items = [item for item in cart_items if not item.product.is_active]
        if unavailable_items:
            CartItem.objects.filter(pk__in=[item.pk for item in unavailable_items]).delete()
            cart_items = [item for item in cart_items if item.product.is_active]
        if not cart_items:
            return JsonResponse({"error": "Giỏ hàng đang trống hoặc các món đã ngừng bán."}, status=400)
        sold_out_items = [
            item.product.name for item in cart_items
            if not product_serviceable_somewhere(item.product)
        ]
        if sold_out_items:
            return JsonResponse(
                {
                    "error": "Các món sau hiện đã hết ở tất cả chi nhánh: "
                    + ", ".join(dict.fromkeys(sold_out_items)) + "."
                },
                status=409,
            )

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

        # Điều phối và gán chi nhánh trong cùng transaction, khóa các chi nhánh
        # ứng viên để tránh hai đơn cùng vượt công suất.
        best_branch, reason, breakdown = select_best_branch(order, lock_branches=True)
        if best_branch is not None:
            order.branch = best_branch
            order.save(update_fields=("branch",))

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


@require_POST
@customer_api
def cancel_order(request, code):
    """Khách tự hủy đơn online khi đơn chưa được chế biến."""
    now = timezone.now()
    with transaction.atomic():
        order = (
            Order.objects.select_for_update()
            .select_related("branch")
            .filter(code=code, customer=request.user)
            .first()
        )
        if order is None:
            return JsonResponse({"error": "Không tìm thấy đơn hàng."}, status=404)
        if order.status == Order.Status.CANCELLED:
            return JsonResponse({"error": "Đơn hàng đã được hủy trước đó."}, status=409)
        if order.status not in (Order.Status.PENDING, Order.Status.CONFIRMED):
            return JsonResponse(
                {
                    "error": (
                        "Chỉ có thể hủy đơn đang chờ chi nhánh xác nhận hoặc đã xác nhận "
                        "nhưng chưa bắt đầu chế biến."
                    )
                },
                status=409,
            )
        if (
            order.payment_method == Order.PaymentMethod.BANK_TRANSFER
            and order.payment_status == Order.PaymentStatus.PAID
        ):
            return JsonResponse(
                {
                    "error": (
                        "Đơn đã thanh toán QR, vui lòng liên hệ chi nhánh để được hỗ trợ hủy/hoàn tiền."
                    )
                },
                status=409,
            )

        items = list(order.items.all())
        if order.branch_id and order.status == Order.Status.CONFIRMED:
            restock_ingredients_for_items(order.branch, items)
            refresh_branch_product_availability(order.branch)

        order.payment_transactions.filter(
            status=PaymentTransaction.Status.PENDING
        ).update(status=PaymentTransaction.Status.VOIDED)
        if order.shipper_id is not None:
            order.shipper = None
        order.status = Order.Status.CANCELLED
        order.save(update_fields=("status", "shipper"))

    order = Order.objects.select_related("branch", "shipper").prefetch_related("items").get(pk=order.pk)
    return JsonResponse({"order": order_payload(order)})

# ================= QUẢN LÝ NGUYÊN VẬT LIỆU =================
MAX_INGREDIENT_QUANTITY = Decimal("99999999.99")


def ingredient_name_exists(branch, name, exclude_pk=None):
    """So trùng tên nguyên liệu không phân biệt hoa/thường (kể cả chữ tiếng Việt)."""
    qs = Ingredient.objects.filter(branch=branch).only("id", "name")
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    target = name.strip().casefold()
    return any(existing.name.strip().casefold() == target for existing in qs)


@require_http_methods(["GET", "POST"])
@branch_api
@branch_roles("branch_admin", "branch_staff")
def branch_ingredient_list(request):
    branch = request.branch_membership.branch

    if request.method == "GET":
        items = Ingredient.objects.filter(branch=branch).order_by("name")
        return JsonResponse({
            "ingredients": [
                {
                    "id": i.id,
                    "name": i.name,
                    "unit": i.unit,
                    "quantity": float(i.quantity),
                    "min_quantity": float(i.min_quantity),
                    "unit_price": float(i.unit_price) if i.unit_price is not None else 0,
                } for i in items
            ]
        })

    data, error = parse_json(request)
    if error:
        return error

    name = text_value(data, "name")
    unit = text_value(data, "unit")
    if not name or not unit:
        return JsonResponse({"error": "Vui lòng nhập tên và đơn vị tính."}, status=400)
    if len(name) > 150 or len(unit) > 20:
        return JsonResponse({"error": "Tên nguyên liệu tối đa 150 ký tự, đơn vị tối đa 20 ký tự."}, status=400)

    raw_min = data.get("min_quantity", 0)
    min_q = Decimal("0") if raw_min in (None, "") else parse_non_negative_decimal(raw_min, MAX_INGREDIENT_QUANTITY)
    if min_q is None:
        return JsonResponse({"error": "Mức tồn tối thiểu không hợp lệ."}, status=400)

    raw_price = data.get("unit_price", 0)
    unit_price = Decimal("0") if raw_price in (None, "") else parse_non_negative_int(raw_price, MAX_MONEY)
    if unit_price is None:
        return JsonResponse({"error": "Đơn giá không hợp lệ."}, status=400)

    if ingredient_name_exists(branch, name):
        return JsonResponse({"error": "Nguyên liệu này đã tồn tại trong chi nhánh."}, status=400)

    try:
        item = Ingredient.objects.create(
            branch=branch,
            name=name,
            unit=unit,
            min_quantity=min_q,
            unit_price=unit_price,
        )
    except IntegrityError:
        return JsonResponse({"error": "Nguyên liệu này đã tồn tại trong chi nhánh."}, status=400)

    refresh_branch_product_availability(branch)

    return JsonResponse({
        "id": item.id,
        "name": item.name,
        "unit": item.unit,
        "quantity": float(item.quantity),
        "min_quantity": float(item.min_quantity),
        "unit_price": float(item.unit_price) if item.unit_price is not None else 0,
    }, status=201)

@require_http_methods(["PATCH", "DELETE"])
@branch_api
@branch_roles("branch_admin", "branch_staff")
def branch_ingredient_detail(request, pk):
    branch = request.branch_membership.branch
    item = get_object_or_404(Ingredient, pk=pk, branch=branch)

    if request.method == "DELETE":
        item.delete()
        refresh_branch_product_availability(branch)
        return JsonResponse({"ok": True})

    data, error = parse_json(request)
    if error:
        return error

    if "quantity" in data:
        quantity = parse_non_negative_decimal(data["quantity"], MAX_INGREDIENT_QUANTITY)
        if quantity is None:
            return JsonResponse({"error": "Số lượng tồn kho không hợp lệ."}, status=400)
        item.quantity = quantity
    if "min_quantity" in data:
        min_q = parse_non_negative_decimal(data["min_quantity"], MAX_INGREDIENT_QUANTITY)
        if min_q is None:
            return JsonResponse({"error": "Mức tồn tối thiểu không hợp lệ."}, status=400)
        item.min_quantity = min_q
    if "unit_price" in data:
        unit_price = parse_non_negative_int(data["unit_price"], MAX_MONEY)
        if unit_price is None:
            return JsonResponse({"error": "Đơn giá không hợp lệ."}, status=400)
        item.unit_price = unit_price
    if "name" in data:
        name = text_value(data, "name")
        if not name or len(name) > 150:
            return JsonResponse({"error": "Tên nguyên liệu không hợp lệ."}, status=400)
        if ingredient_name_exists(branch, name, exclude_pk=item.pk):
            return JsonResponse({"error": "Nguyên liệu này đã tồn tại trong chi nhánh."}, status=400)
        item.name = name
    if "unit" in data:
        unit = text_value(data, "unit")
        if not unit or len(unit) > 20:
            return JsonResponse({"error": "Đơn vị tính không hợp lệ."}, status=400)
        item.unit = unit

    try:
        item.save()
    except IntegrityError:
        return JsonResponse({"error": "Nguyên liệu này đã tồn tại trong chi nhánh."}, status=400)
    refresh_branch_product_availability(branch)
    return JsonResponse({
        "id": item.id,
        "name": item.name,
        "unit": item.unit,
        "quantity": float(item.quantity),
        "min_quantity": float(item.min_quantity),
        "unit_price": float(item.unit_price) if item.unit_price is not None else 0,
    })

# ================= XỬ LÝ LƯU KHO & LỊCH SỬ NHẬP HÀNG =================
@require_http_methods(["POST"])
@branch_api
@branch_roles("branch_admin", "branch_staff")
def branch_inventory_save(request):
    branch = request.branch_membership.branch
    data, error = parse_json(request)
    if error:
        return error

    items_data = data.get("items")
    if not isinstance(items_data, list) or not items_data:
        return JsonResponse({"error": "Không có dữ liệu thay đổi."}, status=400)
    if len(items_data) > 100:
        return JsonResponse({"error": "Mỗi lần chỉ cập nhật tối đa 100 nguyên liệu."}, status=400)
    note, error = clean_note(data.get("note"), field="Ghi chú")
    if error:
        return error

    cleaned = []
    seen_ids = set()
    for item_data in items_data:
        if not isinstance(item_data, dict):
            return JsonResponse({"error": "Dữ liệu nguyên liệu không hợp lệ."}, status=400)
        ing_id = parse_id(item_data.get("id"))
        if ing_id is None:
            return JsonResponse({"error": "Nguyên liệu không hợp lệ."}, status=400)
        if ing_id in seen_ids:
            return JsonResponse({"error": "Mỗi nguyên liệu chỉ được cập nhật một lần trong mỗi phiếu."}, status=400)
        seen_ids.add(ing_id)
        action = item_data.get("action")
        if action not in ("add", "sub"):
            return JsonResponse({"error": "Thao tác kho không hợp lệ."}, status=400)
        qty = parse_positive_decimal(item_data.get("qty"), MAX_INGREDIENT_QUANTITY)
        if qty is None:
            return JsonResponse({"error": "Số lượng thay đổi phải lớn hơn 0 và hợp lệ."}, status=400)
        price = None
        if item_data.get("price") not in (None, ""):
            price = parse_non_negative_int(item_data.get("price"), MAX_MONEY)
            if price is None:
                return JsonResponse({"error": "Đơn giá không hợp lệ."}, status=400)
        cleaned.append((ing_id, action, qty, price))

    details = []
    total_cost = Decimal(0)

    try:
        with transaction.atomic():
            locked = {
                ing.pk: ing
                for ing in Ingredient.objects.select_for_update().filter(
                    branch=branch, pk__in=seen_ids
                )
            }
            missing_ids = [ing_id for ing_id, _action, _qty, _price in cleaned if ing_id not in locked]
            if missing_ids:
                return JsonResponse(
                    {"error": "Không tìm thấy nguyên liệu trong chi nhánh."}, status=400
                )

            updates = []
            for ing_id, action, qty, new_price in cleaned:
                ing = locked[ing_id]
                old_qty = Decimal(str(ing.quantity))
                old_price = Decimal(str(ing.unit_price)) if ing.unit_price else Decimal(0)
                applied_price = new_price if new_price is not None else old_price
                if action == "add":
                    new_qty = old_qty + qty
                    if new_qty > MAX_INGREDIENT_QUANTITY:
                        return JsonResponse(
                            {"error": f"Số lượng tồn của {ing.name} vượt quá giới hạn cho phép."},
                            status=400,
                        )
                    total_cost += qty * applied_price
                else:
                    new_qty = max(Decimal(0), old_qty - qty)
                updates.append((ing, old_qty, old_price, new_qty, applied_price, action, qty))

            for ing, old_qty, old_price, new_qty, applied_price, action, qty in updates:
                ing.quantity = new_qty
                ing.unit_price = applied_price
                ing.save(update_fields=("quantity", "unit_price", "updated_at"))
                details.append({
                    "name": ing.name,
                    "unit": ing.unit,
                    "action": action,
                    "qty_changed": float(qty),
                    "old_qty": float(old_qty),
                    "new_qty": float(new_qty),
                    "old_price": float(old_price),
                    "new_price": float(applied_price),
                })

            code = f"NH-{timezone.localdate():%Y%m%d}-{secrets.token_hex(2).upper()}"

            PurchaseLog.objects.create(
                branch=branch,
                code=code,
                note=note,
                total_amount=total_cost,
                details=details,
            )

            refresh_branch_product_availability(branch)

        return JsonResponse({"ok": True, "code": code})
    except Exception:
        logger.exception("Lỗi lưu kho chi nhánh %s", branch.pk)
        return JsonResponse(
            {"error": "Không thể lưu thay đổi kho. Vui lòng thử lại."}, status=500
        )

@require_http_methods(["GET"])
@branch_api
@branch_roles("branch_admin", "branch_staff")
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


# ================= BÁO CÁO THU CHI CHI NHÁNH =================
def _resolve_branch_finance_range(raw_range):
    """Chuẩn hóa kỳ báo cáo tài chính; trả (key, thông tin kỳ) hoặc (None, None)."""
    key = raw_range.strip() if isinstance(raw_range, str) and raw_range.strip() else "7d"
    today = timezone.localdate()
    if key == "today":
        first_day, label = today, "Hôm nay"
    elif key == "7d":
        first_day, label = today - timedelta(days=6), "7 ngày gần nhất"
    elif key == "30d":
        first_day, label = today - timedelta(days=29), "30 ngày gần nhất"
    elif key == "month":
        first_day, label = today.replace(day=1), f"Tháng {today.month:02d}/{today.year}"
    else:
        return None, None
    return key, {"first_day": first_day, "today": today, "label": label}


def _finance_public_series(row, can_view_payroll):
    """Bỏ lương/lợi nhuận khỏi chuỗi ngày khi người xem là nhân viên chi nhánh."""
    fields = (
        "date", "label", "revenue", "revenue_online", "revenue_dine_in",
        "purchase_cost", "total_cost", "orders",
    )
    public = {field: row[field] for field in fields}
    if can_view_payroll:
        public["payroll_cost"] = row["payroll_cost"]
        public["profit"] = row["profit"]
    return public


@require_http_methods(["GET"])
@branch_api
@branch_roles("branch_admin", "branch_staff")
def branch_finance_report(request):
    """Báo cáo thu chi, doanh thu và dữ liệu biểu đồ tài chính của chi nhánh.

    - Doanh thu: đơn giao hoàn thành đã thu (COD hoặc QR đã thanh toán) theo ngày tạo đơn;
      đơn tại bàn hoàn thành & đã thanh toán theo ngày cập nhật/thanh toán.
    - Chi phí: phiếu nhập kho thực tế + lương phân bổ (lương tháng hiện hành × số ngày / 30).
    - Lương và lợi nhuận chỉ trả cho branch_admin; branch_staff chỉ thấy doanh thu và nhập hàng.
    """
    branch = request.branch_membership.branch
    range_key, range_info = _resolve_branch_finance_range(request.GET.get("range"))
    if range_info is None:
        return JsonResponse(
            {"error": "Khoảng thời gian báo cáo không hợp lệ (today, 7d, 30d, month)."},
            status=400,
        )
    can_view_payroll = request.user.role == "branch_admin"
    first_day = range_info["first_day"]
    today = range_info["today"]
    day_count = (today - first_day).days + 1

    def blank_row(day):
        return {
            "date": day.isoformat(),
            "label": day.strftime("%d/%m"),
            "revenue": 0,
            "revenue_online": 0,
            "revenue_dine_in": 0,
            "purchase_cost": 0,
            "payroll_cost": 0,
            "total_cost": 0,
            "profit": 0,
            "orders": 0,
        }

    series_rows = {
        (first_day + timedelta(days=offset)).isoformat(): blank_row(
            first_day + timedelta(days=offset)
        )
        for offset in range(day_count)
    }

    payment_methods = {
        "cod": {"code": "cod", "name": "COD khi nhận hàng", "tone": "terra", "count": 0, "amount": 0},
        "qr": {"code": "qr", "name": "Chuyển khoản QR", "tone": "ink", "count": 0, "amount": 0},
        "dine_cash": {"code": "dine_cash", "name": "Tiền mặt tại bàn", "tone": "ok", "count": 0, "amount": 0},
        "dine_qr": {"code": "dine_qr", "name": "QR tại bàn", "tone": "gold", "count": 0, "amount": 0},
    }
    item_stats = {}
    recent_entries = []

    def add_top_item(product_id, product_name, quantity, line_total):
        name = (product_name or "").strip() or "Món khác"
        key = f"id:{product_id}" if product_id else "name:" + name.casefold()
        entry = item_stats.setdefault(key, {"name": name, "quantity": 0, "revenue": 0})
        entry["quantity"] += int(quantity or 0)
        entry["revenue"] += int(line_total or 0)

    # Đơn giao hoàn thành đã thu tiền
    online_paid_filter = Q(payment_method=Order.PaymentMethod.CASH) | Q(
        payment_status=Order.PaymentStatus.PAID
    )
    online_orders = (
        Order.objects.filter(
            branch=branch,
            status=Order.Status.COMPLETED,
            created_at__date__range=(first_day, today),
        )
        .filter(online_paid_filter)
        .prefetch_related("items")
        .order_by("-created_at")
    )
    online_revenue = 0
    online_count = 0
    for order in online_orders:
        order_dt = timezone.localtime(order.created_at)
        row = series_rows.get(order_dt.date().isoformat())
        if row is None:
            continue
        amount = int(order.total or 0)
        row["revenue"] += amount
        row["revenue_online"] += amount
        row["orders"] += 1
        online_revenue += amount
        online_count += 1
        method_key = "cod" if order.payment_method == Order.PaymentMethod.CASH else "qr"
        method = payment_methods[method_key]
        method["count"] += 1
        method["amount"] += amount
        for item in order.items.all():
            add_top_item(item.product_id, item.product_name, item.quantity, item.line_total)
        recent_entries.append((
            order.created_at,
            {
                "type": "income",
                "kind": "online",
                "title": "Đơn giao · " + order.code,
                "subtitle": f"{order.recipient_name} · {method['name']}",
                "amount": amount,
                "at": order_dt.strftime("%d/%m %H:%M"),
                "at_iso": order.created_at.isoformat(),
            },
        ))

    # Đơn tại bàn hoàn thành & đã thanh toán
    dine_in_orders = (
        DineInOrder.objects.filter(
            branch=branch,
            status=DineInOrder.Status.COMPLETED,
            payment_status=DineInOrder.PaymentStatus.PAID,
            updated_at__date__range=(first_day, today),
        )
        .select_related("table")
        .prefetch_related("items")
        .order_by("-updated_at")
    )
    dine_in_revenue = 0
    dine_in_count = 0
    for order in dine_in_orders:
        order_dt = timezone.localtime(order.updated_at)
        row = series_rows.get(order_dt.date().isoformat())
        if row is None:
            continue
        amount = int(order.total or 0)
        row["revenue"] += amount
        row["revenue_dine_in"] += amount
        row["orders"] += 1
        dine_in_revenue += amount
        dine_in_count += 1
        dine_method = order.payment_method or DineInOrder.PaymentMethod.QR
        method_key = "dine_cash" if dine_method == DineInOrder.PaymentMethod.CASH else "dine_qr"
        method = payment_methods[method_key]
        method["count"] += 1
        method["amount"] += amount
        for item in order.items.all():
            add_top_item(item.product_id, item.product_name, item.quantity, item.line_total)
        table_name = order.table.name if order.table_id and order.table else f"#{order.pk}"
        recent_entries.append((
            order.updated_at,
            {
                "type": "income",
                "kind": "dine_in",
                "title": "Tại bàn · " + table_name,
                "subtitle": f"Đơn #{order.pk} · {method['name']}",
                "amount": amount,
                "at": order_dt.strftime("%d/%m %H:%M"),
                "at_iso": order.updated_at.isoformat(),
            },
        ))

    # Chi nhập hàng theo phiếu nhập thực tế
    purchases = (
        PurchaseLog.objects.filter(
            branch=branch,
            created_at__date__range=(first_day, today),
        )
        .order_by("-created_at")
    )
    purchase_cost = 0
    purchase_count = 0
    for log in purchases:
        log_dt = timezone.localtime(log.created_at)
        row = series_rows.get(log_dt.date().isoformat())
        if row is None:
            continue
        amount = int(log.total_amount or 0)
        row["purchase_cost"] += amount
        purchase_cost += amount
        purchase_count += 1
        note = (log.note or "").strip()
        recent_entries.append((
            log.created_at,
            {
                "type": "expense",
                "kind": "purchase",
                "title": "Nhập hàng · " + log.code,
                "subtitle": note or "Phiếu nhập kho",
                "amount": amount,
                "at": log_dt.strftime("%d/%m %H:%M"),
                "at_iso": log.created_at.isoformat(),
            },
        ))

    # Lương phân bổ theo kỳ (chỉ quản trị chi nhánh được xem)
    salary_cost = 0
    monthly_salary_total = Decimal("0")
    payroll_daily = Decimal("0")
    if can_view_payroll:
        memberships = (
            BranchMembership.objects.filter(branch=branch, user__is_active=True)
            .select_related("salary")
        )
        for membership in memberships:
            salary = _get_membership_salary(membership)
            if salary:
                monthly_salary_total += salary.net_salary
        if monthly_salary_total > 0:
            payroll_daily = (monthly_salary_total / Decimal("30")).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        salary_cost = int(payroll_daily) * day_count

    for row in series_rows.values():
        row["payroll_cost"] = int(payroll_daily) if can_view_payroll else 0
        row["total_cost"] = row["purchase_cost"] + row["payroll_cost"]
        row["profit"] = row["revenue"] - row["total_cost"]

    total_revenue = online_revenue + dine_in_revenue
    total_orders = online_count + dine_in_count
    total_cost = purchase_cost + salary_cost
    profit = total_revenue - total_cost
    profit_margin = round(profit / total_revenue * 100, 1) if total_revenue else 0
    summary = {
        "revenue": total_revenue,
        "online_revenue": online_revenue,
        "dine_in_revenue": dine_in_revenue,
        "completed_orders": total_orders,
        "online_orders": online_count,
        "dine_in_orders": dine_in_count,
        "avg_order_value": int(round(total_revenue / total_orders)) if total_orders else 0,
        "revenue_per_day": int(round(total_revenue / day_count)) if day_count else 0,
        "purchase_cost": purchase_cost,
        "purchase_count": purchase_count,
        "total_cost": total_cost,
    }
    if can_view_payroll:
        summary.update({
            "salary_cost": salary_cost,
            "monthly_salary_total": int(monthly_salary_total),
            "profit": profit,
            "profit_margin": profit_margin,
        })

    payment_total = sum(method["amount"] for method in payment_methods.values())
    payment_rows = []
    for method in payment_methods.values():
        if method["count"] <= 0:
            continue
        payment_rows.append({
            **method,
            "share": round(method["amount"] / payment_total * 100, 1) if payment_total else 0,
        })

    expense_breakdown = [{
        "code": "purchase",
        "name": "Nhập hàng",
        "amount": purchase_cost,
        "tone": "terra",
        "share": round(purchase_cost / total_cost * 100, 1) if total_cost else 0,
    }]
    if can_view_payroll:
        expense_breakdown.append({
            "code": "payroll",
            "name": "Lương phân bổ",
            "amount": salary_cost,
            "tone": "ink",
            "share": round(salary_cost / total_cost * 100, 1) if total_cost else 0,
        })

    total_quantity = sum(item["quantity"] for item in item_stats.values())
    top_items = sorted(
        item_stats.values(),
        key=lambda item: (-item["quantity"], -item["revenue"], item["name"].casefold()),
    )[:6]
    for item in top_items:
        item["quantity_share"] = (
            round(item["quantity"] / total_quantity * 100, 1) if total_quantity else 0
        )

    recent_entries.sort(key=lambda pair: pair[0], reverse=True)
    recent_transactions = [entry for _, entry in recent_entries[:8]]

    return JsonResponse({
        "branch": {"id": branch.id, "name": branch.name},
        "range": range_key,
        "range_label": range_info["label"],
        "date_from": first_day.isoformat(),
        "date_to": today.isoformat(),
        "date_from_display": first_day.strftime("%d/%m/%Y"),
        "date_to_display": today.strftime("%d/%m/%Y"),
        "days": day_count,
        "updated_at": timezone.localtime().strftime("%H:%M %d/%m/%Y"),
        "can_view_payroll": can_view_payroll,
        "summary": summary,
        "series": [
            _finance_public_series(
                series_rows[(first_day + timedelta(days=offset)).isoformat()],
                can_view_payroll,
            )
            for offset in range(day_count)
        ],
        "payment_methods": payment_rows,
        "expense_breakdown": expense_breakdown,
        "top_items": top_items,
        "recent_transactions": recent_transactions,
    })


# ================= LỊCH SỬ ĐƠN HÀNG CHI NHÁNH =================
@require_http_methods(["GET"])
@branch_api
@branch_roles("branch_admin", "branch_staff")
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
@branch_roles("branch_admin", "branch_staff")
def branch_table_list(request):
    branch = request.branch_membership.branch

    if request.method == "GET":
        tables = Table.objects.filter(branch=branch).order_by("name")
        return JsonResponse({
            "tables": [
                {
                    "id": t.id,
                    "name": t.name,
                    "qr_code": str(t.qr_code),
                    "status": t.status,
                    "status_label": t.get_status_display(),
                } for t in tables
            ]
        })

    data, error = parse_json(request)
    if error:
        return error

    name = text_value(data, "name")
    if not name:
        return JsonResponse({"error": "Vui lòng nhập tên bàn."}, status=400)
    if len(name) > 50:
        return JsonResponse({"error": "Tên bàn tối đa 50 ký tự."}, status=400)

    if Table.objects.filter(branch=branch, name=name).exists():
        return JsonResponse({"error": "Tên bàn này đã tồn tại trong chi nhánh."}, status=400)

    table = Table.objects.create(branch=branch, name=name)
    return JsonResponse({
        "id": table.id,
        "name": table.name,
        "qr_code": str(table.qr_code),
        "status": table.status,
        "status_label": table.get_status_display(),
    }, status=201)

@require_http_methods(["PATCH", "DELETE"])
@branch_api
@branch_roles("branch_admin", "branch_staff")
def branch_table_detail(request, pk):
    branch = request.branch_membership.branch
    table = get_object_or_404(Table, pk=pk, branch=branch)

    if request.method == "DELETE":
        if table.orders.exists() or table.payment_transactions.exists():
            return JsonResponse(
                {"error": "Bàn đã có đơn hàng hoặc giao dịch thanh toán, không thể xóa."},
                status=409,
            )
        if table.status == Table.Status.OCCUPIED:
            return JsonResponse(
                {"error": "Bàn đang có khách, vui lòng thanh toán trước khi xóa."},
                status=409,
            )
        table.delete()
        return JsonResponse({"ok": True})

    data, error = parse_json(request)
    if error:
        return error

    if "name" in data:
        name = text_value(data, "name")
        if not name or len(name) > 50:
            return JsonResponse({"error": "Tên bàn không hợp lệ (tối đa 50 ký tự)."}, status=400)
        if Table.objects.filter(branch=branch, name=name).exclude(pk=table.pk).exists():
            return JsonResponse({"error": "Tên bàn này đã tồn tại trong chi nhánh."}, status=400)
        table.name = name
    if "status" in data:
        if data["status"] not in Table.Status.values:
            return JsonResponse({"error": "Trạng thái bàn không hợp lệ."}, status=400)
        table.status = data["status"]
    table.save()
    return JsonResponse({
        "ok": True,
        "id": table.id,
        "name": table.name,
        "qr_code": str(table.qr_code),
        "status": table.status,
        "status_label": table.get_status_display(),
    })


@require_POST
@branch_api
@branch_roles("branch_admin", "branch_staff")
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
@branch_roles("branch_admin", "branch_staff")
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
                "name": item.product_name,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "line_total": item.line_total,
                "note": item.note,
            } for item in order.items.all()
        ],
    }

@require_http_methods(["GET"])
@branch_api
@branch_roles("branch_admin", "branch_staff")
def branch_dine_in_orders(request):
    branch = request.branch_membership.branch
    orders = (
        DineInOrder.objects.filter(branch=branch)
        .select_related("table")
        .prefetch_related("items")[:50]
    )
    return JsonResponse({"orders": [dine_in_order_payload(o) for o in orders]})

DINE_IN_TRANSITIONS = {
    DineInOrder.Status.PENDING: (
        DineInOrder.Status.PREPARING,
        DineInOrder.Status.CANCELLED,
    ),
    DineInOrder.Status.PREPARING: (
        DineInOrder.Status.SERVED,
        DineInOrder.Status.CANCELLED,
    ),
    DineInOrder.Status.SERVED: (
        DineInOrder.Status.CANCELLED,
    ),
}

@require_http_methods(["POST"])
@branch_api
@branch_roles("branch_admin", "branch_staff")
def update_dine_in_order_status(request, pk):
    branch = request.branch_membership.branch
    data, error = parse_json(request)
    if error:
        return error
    new_status = data.get("status")
    if new_status not in DineInOrder.Status.values:
        return JsonResponse({"error": "Trạng thái không hợp lệ."}, status=400)
    if new_status == DineInOrder.Status.COMPLETED:
        return JsonResponse(
            {"error": "Đơn chỉ được hoàn thành sau khi xác nhận thanh toán."},
            status=400,
        )

    with transaction.atomic():
        order = (
            DineInOrder.objects.select_for_update()
            .select_related("table")
            .filter(pk=pk, branch=branch)
            .first()
        )
        if order is None:
            return JsonResponse({"error": "Không tìm thấy đơn tại bàn."}, status=404)
        table = Table.objects.select_for_update().get(pk=order.table_id)
        if new_status not in DINE_IN_TRANSITIONS.get(order.status, ()):
            return JsonResponse(
                {"error": "Không thể chuyển đơn sang trạng thái này."},
                status=409,
            )
        if new_status == DineInOrder.Status.CANCELLED:
            if order.payment_status == DineInOrder.PaymentStatus.PAID:
                return JsonResponse(
                    {"error": "Đơn đã thanh toán, không thể hủy."}, status=409
                )
            if order.payment_transactions.filter(
                status=DineInPaymentTransaction.Status.PENDING
            ).exists():
                return JsonResponse(
                    {"error": "Đơn đang nằm trong giao dịch QR chờ xác nhận, chưa thể hủy."},
                    status=409,
                )

        old_status = order.status
        order.status = new_status

        order_items = list(order.items.select_related("product").all())
        product_quantities = {}
        for item in order_items:
            if item.product_id:
                product_quantities[item.product_id] = (
                    product_quantities.get(item.product_id, 0) + item.quantity
                )
        needs = ingredient_needs_from_quantities(product_quantities)

        if old_status == DineInOrder.Status.PENDING and new_status == DineInOrder.Status.PREPARING:
            shortages = deduct_ingredients_for_needs(branch, needs)
            if shortages:
                return JsonResponse(
                    {
                        "error": (
                            "Chi nhánh không đủ nguyên liệu để chế biến đơn: "
                            + format_ingredient_shortage(shortages) + "."
                        )
                    },
                    status=409,
                )
            refresh_branch_product_availability(branch)
        elif old_status == DineInOrder.Status.PREPARING and new_status == DineInOrder.Status.CANCELLED:
            # Đơn đã trừ kho khi chuyển sang chế biến nhưng chưa phục vụ → hoàn kho.
            restock_ingredients_for_needs(branch, needs)
            refresh_branch_product_availability(branch)

        order.save(update_fields=("status", "updated_at"))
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
        elif table.status != Table.Status.OCCUPIED:
            table.status = Table.Status.OCCUPIED
            table.save(update_fields=("status",))
    return JsonResponse({"ok": True, "status": order.status})

# ================= DÀNH CHO KHÁCH HÀNG QUÉT MÃ QR =================
@require_http_methods(["GET"])
def public_table_info(request, qr_code):
    try:
        table = (
            Table.objects.select_related("branch")
            .filter(qr_code=qr_code, branch__is_active=True)
            .first()
        )
    except (ValidationError, ValueError, TypeError):
        table = None
    if table is None:
        return JsonResponse(
            {"error": "Bàn không tồn tại hoặc chi nhánh hiện không hoạt động."},
            status=404,
        )
    return JsonResponse({
        "table_id": table.id,
        "table_name": table.name,
        "branch_id": table.branch_id,
        "branch_name": table.branch.name,
        "is_accepting_orders": table.branch.is_accepting_orders,
        "status": table.status,
    })

@csrf_exempt
@require_http_methods(["POST"])
def public_create_dine_in_order(request):
    data, error = parse_json(request)
    if error:
        return error

    qr_code = data.get("qr_code")
    if not isinstance(qr_code, str) or not qr_code.strip():
        return JsonResponse({"error": "Thiếu thông tin bàn."}, status=400)
    note, error = clean_note(data.get("note"), field="Ghi chú")
    if error:
        return error

    items_data = data.get("items")
    if not isinstance(items_data, list) or not items_data:
        return JsonResponse({"error": "Vui lòng chọn ít nhất một món."}, status=400)
    if len(items_data) > MAX_DINE_IN_ITEMS:
        return JsonResponse(
            {"error": f"Mỗi đơn chỉ được chọn tối đa {MAX_DINE_IN_ITEMS} món."},
            status=400,
        )

    try:
        table = (
            Table.objects.select_related("branch")
            .filter(qr_code=qr_code.strip(), branch__is_active=True)
            .first()
        )
    except (ValidationError, ValueError, TypeError):
        table = None
    if table is None:
        return JsonResponse(
            {"error": "Bàn không tồn tại hoặc chi nhánh hiện không hoạt động."},
            status=404,
        )
    if not table.branch.is_accepting_orders:
        return JsonResponse(
            {"error": "Chi nhánh đang tạm ngưng nhận đơn."}, status=409
        )

    cleaned_items = []
    for item in items_data:
        if not isinstance(item, dict):
            return JsonResponse({"error": "Dữ liệu món ăn không hợp lệ."}, status=400)
        product_code = item.get("product_code")
        if not isinstance(product_code, str) or not product_code.strip():
            return JsonResponse({"error": "Mã món ăn không hợp lệ."}, status=400)
        quantity = parse_positive_int(item.get("quantity", 1), max_value=20)
        if quantity is None:
            return JsonResponse(
                {"error": "Số lượng mỗi món phải là số nguyên từ 1 đến 20."}, status=400
            )
        item_note, error = clean_note(item.get("note"), field="Ghi chú món ăn")
        if error:
            return error
        cleaned_items.append((product_code.strip(), quantity, item_note))

    product_codes = {code for code, _qty, _note in cleaned_items}
    products = {
        product.code: product
        for product in Product.objects.filter(code__in=product_codes, is_active=True)
    }
    if len(products) != len(product_codes):
        return JsonResponse(
            {"error": "Một số món không tồn tại hoặc hiện không được bán."}, status=400
        )
    unavailable_codes = set(
        BranchProductAvailability.objects.filter(
            branch=table.branch,
            product_id__in=product_codes,
            status=BranchProductAvailability.Status.OUT_OF_STOCK,
        ).values_list("product_id", flat=True)
    )
    if unavailable_codes:
        names = ", ".join(products[code].name for code in sorted(unavailable_codes))
        return JsonResponse(
            {"error": f"Một số món hiện tạm hết: {names}."}, status=400
        )

    product_quantities = {}
    for code, qty, _note in cleaned_items:
        product_id = products[code].pk
        product_quantities[product_id] = product_quantities.get(product_id, 0) + qty
    shortages = ingredient_shortage_for_needs(
        table.branch, ingredient_needs_from_quantities(product_quantities),
    )
    if shortages:
        return JsonResponse(
            {
                "error": (
                    "Chi nhánh không đủ nguyên liệu để chế biến: "
                    + format_ingredient_shortage(shortages) + "."
                )
            },
            status=400,
        )

    with transaction.atomic():
        table = (
            Table.objects.select_for_update().select_related("branch").get(pk=table.pk)
        )
        branch = Branch.objects.select_for_update().get(pk=table.branch_id)
        if not branch.is_active:
            return JsonResponse(
                {"error": "Chi nhánh hiện không hoạt động."}, status=404
            )
        if not branch.is_accepting_orders:
            return JsonResponse(
                {"error": "Chi nhánh đang tạm ngưng nhận đơn."}, status=409
            )
        capacity = branch.max_capacity or 0
        open_orders = DineInOrder.objects.filter(
            branch=branch, status__in=DINE_IN_OPEN_STATUSES,
        ).count()
        if capacity <= 0 or open_orders >= capacity:
            return JsonResponse(
                {"error": "Chi nhánh đã đủ tải, chưa thể nhận thêm đơn tại bàn."},
                status=409,
            )
        if table.status != Table.Status.OCCUPIED:
            table.status = Table.Status.OCCUPIED
            table.save(update_fields=("status",))
        total = sum(products[code].price * qty for code, qty, _note in cleaned_items)
        order = DineInOrder.objects.create(
            branch=table.branch, table=table, note=note, total=total
        )
        DineInOrderItem.objects.bulk_create([
            DineInOrderItem(
                order=order,
                product=products[code],
                product_name=products[code].name,
                unit_price=products[code].price,
                quantity=qty,
                note=item_note,
            )
            for code, qty, item_note in cleaned_items
        ])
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
        for branch in Branch.objects.filter(is_active=True):
            refresh_branch_product_availability(branch)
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
        for branch in Branch.objects.filter(is_active=True):
            refresh_branch_product_availability(branch)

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
    if order.status == Order.Status.CANCELLED:
        return JsonResponse({"error": "Đơn hàng đã bị hủy, không thể tạo thanh toán."}, status=409)
    if order.payment_status == Order.PaymentStatus.PAID:
        return JsonResponse({"error": "Đơn hàng đã được thanh toán."}, status=409)
    if order.total <= 0:
        return JsonResponse({"error": "Số tiền thanh toán phải lớn hơn 0."}, status=400)
    config_error = checkout_configuration_error()
    if config_error:
        return JsonResponse({"error": config_error}, status=503)

    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.status == Order.Status.CANCELLED:
            return JsonResponse({"error": "Đơn hàng đã bị hủy, không thể tạo thanh toán."}, status=409)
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
@branch_roles("branch_admin", "branch_staff")
def branch_product_availability(request):
    branch = request.branch_membership.branch

    if request.method == "GET":
        products = Product.objects.filter(is_active=True)
        avail_map = {
            av.product_id: av.status
            for av in BranchProductAvailability.objects.filter(branch=branch)
        }

        recipe_map = {}
        for r in ProductIngredient.objects.filter(product__in=products):
            recipe_map.setdefault(r.product_id, []).append({
                "name": r.ingredient_name,
                "qty": float(r.quantity_per_portion),
                "unit": r.unit,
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
                "ingredients": recipe_map.get(p.code, []),
            })
        return JsonResponse({"products": data})

    # POST: Cập nhật trạng thái
    data, error = parse_json(request)
    if error:
        return error

    product_code = data.get("product_code")
    new_status = data.get("status")

    if not isinstance(product_code, str) or not product_code.strip():
        return JsonResponse({"error": "Mã món ăn không hợp lệ."}, status=400)
    if new_status not in BranchProductAvailability.Status.values:
        return JsonResponse({"error": "Trạng thái không hợp lệ."}, status=400)

    product = Product.objects.filter(code=product_code.strip(), is_active=True).first()
    if product is None:
        return JsonResponse({"error": "Món ăn không tồn tại hoặc đã ngừng bán."}, status=404)

    av, created = BranchProductAvailability.objects.get_or_create(
        branch=branch,
        product=product,
        defaults={"status": new_status},
    )
    if not created:
        av.status = new_status
        av.save(update_fields=("status", "updated_at"))

    return JsonResponse({"ok": True, "status": av.status})


@require_http_methods(["GET"])
@branch_api
def branch_members_list(request):
    """Lấy danh sách thành viên của chi nhánh hiện tại (chỉ branch_admin)."""
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được xem danh sách thành viên."}, status=403)
    branch = request.branch_membership.branch
    memberships = (
        BranchMembership.objects.filter(branch=branch)
        .select_related("user")
        .order_by("user__username")
    )
    return JsonResponse({
        "members": [
            {
                "id": m.user_id,
                "username": m.user.username,
                "role": m.user.role,
                "phone": m.user.phone or "",
                "is_active": m.user.is_active,
                "full_name": m.user.get_full_name() or m.user.username,
                "email": m.user.email or "",
                "date_joined": m.user.date_joined.isoformat() if m.user.date_joined else "",
            }
            for m in memberships
        ],
    })


def _member_payload(user):
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "phone": user.phone or "",
        "is_active": user.is_active,
        "full_name": user.get_full_name() or user.username,
        "email": user.email or "",
    }


@require_http_methods(["POST"])
@branch_api
def branch_member_add(request):
    """Thêm thành viên mới vào chi nhánh hiện tại (chỉ branch_admin)."""
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được thêm thành viên."}, status=403)

    payload, error_response = parse_json(request)
    if error_response:
        return error_response

    username = text_value(payload, "username")
    role = text_value(payload, "role")
    phone = text_value(payload, "phone")
    full_name = text_value(payload, "full_name")
    email = text_value(payload, "email")
    raw_password = payload.get("password")

    if not username:
        return JsonResponse({"error": "Vui lòng nhập tên tài khoản."}, status=400)
    if len(username) < 3:
        return JsonResponse({"error": "Tên đăng nhập phải có ít nhất 3 ký tự."}, status=400)
    try:
        User._meta.get_field("username").clean(username, None)
    except ValidationError:
        return JsonResponse(
            {"error": "Tên đăng nhập chỉ gồm chữ, số và các ký tự @ . + - _ (tối đa 150 ký tự)."},
            status=400,
        )

    if role not in ("branch_admin", "branch_staff", "delivery"):
        return JsonResponse(
            {"error": "Vai trò không hợp lệ (chỉ có thể thêm quản trị chi nhánh, nhân viên chi nhánh hoặc shipper)."},
            status=400,
        )

    if len(full_name) > 150:
        return JsonResponse({"error": "Họ tên tối đa 150 ký tự."}, status=400)

    if phone and not re.fullmatch(r"0\d{9,10}", phone):
        return JsonResponse(
            {"error": "Số điện thoại phải gồm 10 hoặc 11 chữ số và bắt đầu bằng 0."},
            status=400,
        )

    if email:
        if len(email) > 254:
            return JsonResponse({"error": "Email tối đa 254 ký tự."}, status=400)
        try:
            validate_email(email)
        except ValidationError:
            return JsonResponse({"error": "Email không hợp lệ."}, status=400)

    if raw_password is None or raw_password == "":
        generated_password = True
        password = get_random_string(16)
    else:
        if not isinstance(raw_password, str):
            return JsonResponse({"error": "Mật khẩu không hợp lệ."}, status=400)
        if len(raw_password) < 6:
            return JsonResponse({"error": "Mật khẩu phải có ít nhất 6 ký tự."}, status=400)
        if len(raw_password) > 128:
            return JsonResponse({"error": "Mật khẩu tối đa 128 ký tự."}, status=400)
        generated_password = False
        password = raw_password

    branch = request.branch_membership.branch

    if User.objects.filter(username=username).exists():
        return JsonResponse({"error": "Tên tài khoản đã tồn tại."}, status=400)
    if phone and User.objects.filter(phone=phone).exists():
        return JsonResponse({"error": "Số điện thoại đã được sử dụng."}, status=400)

    first_name, last_name = _split_full_name(full_name)

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                password=password,
                role=role,
                phone=phone or None,
                email=email,
                first_name=first_name,
                last_name=last_name,
                is_active=True,
            )
            BranchMembership.objects.create(user=user, branch=branch)
    except IntegrityError:
        return JsonResponse(
            {"error": "Tên đăng nhập hoặc số điện thoại đã được sử dụng."}, status=400
        )
    except Exception:
        logger.exception("Không thể thêm thành viên vào chi nhánh %s", branch.pk)
        return JsonResponse(
            {"error": "Không thể tạo tài khoản. Vui lòng thử lại."}, status=500
        )

    response_data = {
        "ok": True,
        "generated_password": generated_password,
        "member": _member_payload(user),
    }
    if generated_password:
        # Mật khẩu tạm chỉ trả về một lần ngay sau khi tạo để quản trị viên
        # bàn giao cho nhân viên; không lưu dạng rõ và không nằm trong danh sách.
        response_data["temporary_password"] = password
    return JsonResponse(response_data)


@require_http_methods(["DELETE"])
@branch_api
def branch_member_remove(request, user_id):
    """Xóa một thành viên khỏi chi nhánh hiện tại (chỉ branch_admin)."""
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được xóa thành viên."}, status=403)

    branch = request.branch_membership.branch
    with transaction.atomic():
        membership = (
            BranchMembership.objects.select_for_update()
            .select_related("user")
            .filter(user_id=user_id, branch=branch)
            .first()
        )
        if membership is None:
            return JsonResponse({"error": "Thành viên không thuộc chi nhánh của bạn."}, status=404)

        # Không cho phép tự xóa chính mình
        if membership.user_id == request.user.id:
            return JsonResponse({"error": "Không thể xóa chính mình khỏi chi nhánh."}, status=400)

        user = membership.user

        if user.is_active:
            if user.role == "branch_admin":
                other_admin_exists = (
                    BranchMembership.objects.filter(
                        branch=branch,
                        user__role="branch_admin",
                        user__is_active=True,
                    )
                    .exclude(user_id=user.id)
                    .exists()
                )
                if not other_admin_exists:
                    return JsonResponse(
                        {"error": "Không thể xóa admin cuối cùng của chi nhánh."}, status=400
                    )

            if user.role == "delivery" and Order.objects.filter(
                branch=branch,
                shipper_id=user.id,
                status=Order.Status.DELIVERING,
            ).exists():
                return JsonResponse(
                    {"error": "Shipper đang có đơn hàng chưa hoàn tất, không thể xóa."},
                    status=409,
                )

        membership.delete()
        # Vô hiệu hóa tài khoản user thay vì hard delete để giữ trace
        if user.is_active:
            user.is_active = False
            user.save(update_fields=("is_active",))

    return JsonResponse({"ok": True, "removed": user_id})


@require_http_methods(["PATCH"])
@branch_api
def branch_member_change_role(request, user_id):
    """Đổi vai trò của thành viên (chỉ branch_admin)."""
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được đổi vai trò."}, status=403)

    payload, error_response = parse_json(request)
    if error_response:
        return error_response

    new_role = text_value(payload, "role")
    if new_role not in ("branch_admin", "branch_staff", "delivery"):
        return JsonResponse({"error": "Vai trò không hợp lệ."}, status=400)

    branch = request.branch_membership.branch
    with transaction.atomic():
        membership = (
            BranchMembership.objects.select_for_update()
            .select_related("user")
            .filter(user_id=user_id, branch=branch)
            .first()
        )
        if membership is None:
            return JsonResponse({"error": "Thành viên không thuộc chi nhánh của bạn."}, status=404)

        user = membership.user

        # Không cho phép tự đổi vai trò chính mình
        if user.id == request.user.id:
            return JsonResponse({"error": "Không thể đổi vai trò chính mình."}, status=400)

        if not user.is_active:
            return JsonResponse(
                {"error": "Thành viên đã ngừng hoạt động, không thể đổi vai trò."}, status=400
            )

        if user.role != new_role:
            # Nếu đang hạ cấp admin cuối cùng, kiểm tra
            if user.role == "branch_admin" and new_role != "branch_admin":
                other_admin_exists = (
                    BranchMembership.objects.filter(
                        branch=branch,
                        user__role="branch_admin",
                        user__is_active=True,
                    )
                    .exclude(user_id=user.id)
                    .exists()
                )
                if not other_admin_exists:
                    return JsonResponse(
                        {"error": "Không thể hạ cấp admin cuối cùng của chi nhánh."}, status=400
                    )
            user.role = new_role
            user.save(update_fields=("role",))

    return JsonResponse({"ok": True, "member": _member_payload(user)})


@require_http_methods(["GET"])
@branch_api
def branch_members_stats(request):
    """Lấy thống kê thành viên của chi nhánh (chỉ branch_admin)."""
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được xem thống kê."}, status=403)

    branch = request.branch_membership.branch
    memberships = BranchMembership.objects.filter(branch=branch)
    stats = memberships.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(user__is_active=True)),
        branch_admin=Count("id", filter=Q(user__is_active=True, user__role="branch_admin")),
        branch_staff=Count("id", filter=Q(user__is_active=True, user__role="branch_staff")),
        delivery=Count("id", filter=Q(user__is_active=True, user__role="delivery")),
    )
    total = stats["total"] or 0
    active = stats["active"] or 0
    return JsonResponse({
        "total": total,
        "active": active,
        "inactive": total - active,
        "branch_admin": stats["branch_admin"] or 0,
        "branch_staff": stats["branch_staff"] or 0,
        "delivery": stats["delivery"] or 0,
    })


def _get_membership_salary(membership):
    """Lấy EmployeeSalary của membership nếu có; không ném lỗi khi chưa cấu hình."""
    try:
        return membership.salary
    except EmployeeSalary.DoesNotExist:
        return None


def _split_full_name(full_name):
    parts = full_name.split(None, 1)
    if not parts:
        return "", ""
    return parts[0], parts[1] if len(parts) > 1 else ""


def _resolve_payroll_period(raw_period):
    """Trả (period_month, error_response)."""
    if raw_period:
        period_month = parse_period_month(raw_period)
        if period_month is None:
            return None, JsonResponse(
                {"error": "Định dạng tháng không hợp lệ (YYYY-MM)."}, status=400
            )
        return period_month, None
    today = timezone.localdate()
    return date(today.year, today.month, 1), None


def _payroll_payload(payroll):
    staff = payroll.staff
    full_name = staff.get_full_name() or staff.username
    period_value = payroll.period_month.strftime("%Y-%m")
    return {
        "id": payroll.id,
        "staff_id": payroll.staff_id,
        "username": staff.username,
        "full_name": full_name,
        "staff_name": full_name,
        "role": staff.role,
        "period": period_value,
        "period_display": payroll.period_month.strftime("%m/%Y"),
        "base_salary": str(payroll.base_salary),
        "allowance": str(payroll.allowance),
        "deduction": str(payroll.deduction),
        "net_salary": str(payroll.net_salary),
        "status": payroll.status,
        "status_display": payroll.get_status_display(),
        "notes": payroll.notes,
        "created_at": payroll.created_at.isoformat() if payroll.created_at else "",
        "updated_at": payroll.updated_at.isoformat() if payroll.updated_at else "",
        "approved_at": payroll.approved_at.isoformat() if payroll.approved_at else "",
        "paid_at": payroll.paid_at.isoformat() if payroll.paid_at else "",
    }


@require_http_methods(["GET"])
@branch_api
def branch_payroll_list(request):
    """Lấy danh sách lương tháng của chi nhánh (chỉ branch_admin)."""
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được xem lương."}, status=403)

    branch = request.branch_membership.branch
    period_month, error = _resolve_payroll_period(request.GET.get("period"))
    if error:
        return error
    search = request.GET.get("search", "").strip()[:150]

    # Chỉ lấy nhân viên đang hoạt động của chi nhánh này
    memberships = (
        BranchMembership.objects.filter(branch=branch, user__is_active=True)
        .select_related("user", "salary")
        .order_by("user__username")
    )
    if search:
        memberships = memberships.filter(
            Q(user__username__icontains=search)
            | Q(user__first_name__icontains=search)
            | Q(user__last_name__icontains=search)
        )

    payrolls = EmployeePayroll.objects.filter(
        branch=branch,
        period_month=period_month,
    ).select_related("staff")
    payroll_map = {p.staff_id: p for p in payrolls}

    period_value = period_month.strftime("%Y-%m")
    period_display = period_month.strftime("%m/%Y")
    data = []
    for m in memberships:
        user = m.user
        payroll = payroll_map.get(user.id)
        if payroll:
            payload = _payroll_payload(payroll)
            payload["is_existing"] = True
            data.append(payload)
        else:
            salary = _get_membership_salary(m)
            base = salary.base_salary if salary else Decimal("0")
            allowance = salary.allowance if salary else Decimal("0")
            deduction = salary.deduction if salary else Decimal("0")
            net = base + allowance - deduction
            full_name = user.get_full_name() or user.username
            data.append({
                "id": None,
                "staff_id": user.id,
                "username": user.username,
                "full_name": full_name,
                "staff_name": full_name,
                "role": user.role,
                "period": period_value,
                "period_display": period_display,
                "base_salary": str(base),
                "allowance": str(allowance),
                "deduction": str(deduction),
                "net_salary": str(net),
                "status": EmployeePayroll.Status.PENDING,
                "status_display": "Chờ duyệt",
                "notes": "",
                "created_at": "",
                "updated_at": "",
                "approved_at": "",
                "paid_at": "",
                "is_existing": False,
            })

    return JsonResponse({
        "payrolls": data,
        "period": period_value,
        "period_display": period_display,
    })


@require_http_methods(["GET"])
@branch_api
def branch_payroll_stats(request):
    """Lấy thống kê lương tháng của chi nhánh (chỉ branch_admin)."""
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được xem thống kê lương."}, status=403)

    branch = request.branch_membership.branch
    period_month, error = _resolve_payroll_period(request.GET.get("period"))
    if error:
        return error

    payrolls = EmployeePayroll.objects.filter(branch=branch, period_month=period_month)
    totals = payrolls.aggregate(
        total=Sum("net_salary"),
        paid=Sum("net_salary", filter=Q(status=EmployeePayroll.Status.PAID)),
        approved=Sum("net_salary", filter=Q(status=EmployeePayroll.Status.APPROVED)),
        pending=Sum("net_salary", filter=Q(status=EmployeePayroll.Status.PENDING)),
        rejected=Sum("net_salary", filter=Q(status=EmployeePayroll.Status.REJECTED)),
        total_staff=Count("id"),
        paid_count=Count("id", filter=Q(status=EmployeePayroll.Status.PAID)),
        approved_count=Count("id", filter=Q(status=EmployeePayroll.Status.APPROVED)),
        pending_count=Count("id", filter=Q(status=EmployeePayroll.Status.PENDING)),
        rejected_count=Count("id", filter=Q(status=EmployeePayroll.Status.REJECTED)),
    )

    payroll_staff_ids = set(payrolls.values_list("staff_id", flat=True))
    memberships = (
        BranchMembership.objects.filter(branch=branch, user__is_active=True)
        .select_related("salary")
    )
    staff_without_payroll = 0
    potential_total = Decimal("0")
    for m in memberships:
        salary = _get_membership_salary(m)
        if salary:
            potential_total += salary.net_salary
        if m.user_id not in payroll_staff_ids:
            staff_without_payroll += 1

    return JsonResponse({
        "period": period_month.strftime("%Y-%m"),
        "period_display": period_month.strftime("%m/%Y"),
        "total_payroll_fund": str(totals["total"] or 0),
        "paid_amount": str(totals["paid"] or 0),
        "approved_amount": str(totals["approved"] or 0),
        "pending_amount": str(totals["pending"] or 0),
        "rejected_amount": str(totals["rejected"] or 0),
        "total_staff_with_payroll": totals["total_staff"] or 0,
        "paid_count": totals["paid_count"] or 0,
        "approved_count": totals["approved_count"] or 0,
        "pending_count": totals["pending_count"] or 0,
        "rejected_count": totals["rejected_count"] or 0,
        "staff_without_payroll": staff_without_payroll,
        "potential_total_fund": str(potential_total),
    })


@require_http_methods(["POST"])
@branch_api
def branch_payroll_upsert(request):
    """Tạo mới hoặc cập nhật lương tháng cho một nhân viên (chỉ branch_admin)."""
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được cấu hình lương."}, status=403)

    payload, error_response = parse_json(request)
    if error_response:
        return error_response

    staff_id = parse_id(payload.get("staff_id"))
    if staff_id is None:
        return JsonResponse({"error": "Nhân viên không hợp lệ."}, status=400)
    period_month = parse_period_month(payload.get("period"))
    if period_month is None:
        return JsonResponse({"error": "Định dạng tháng không hợp lệ (YYYY-MM)."}, status=400)

    amounts = {}
    for field, label in (
        ("base_salary", "Lương cơ bản"),
        ("allowance", "Phụ cấp"),
        ("deduction", "Khấu trừ"),
    ):
        raw_value = payload.get(field, 0)
        if raw_value in (None, ""):
            value = 0
        else:
            value = parse_non_negative_int(raw_value, MAX_MONEY)
        if value is None:
            return JsonResponse({"error": f"{label} không hợp lệ."}, status=400)
        amounts[field] = int(value)

    base_salary = amounts["base_salary"]
    allowance = amounts["allowance"]
    deduction = amounts["deduction"]
    if deduction > base_salary + allowance:
        return JsonResponse(
            {"error": "Khấu trừ không được lớn hơn tổng lương cơ bản và phụ cấp."},
            status=400,
        )
    net_salary = base_salary + allowance - deduction

    notes, error = clean_note(payload.get("notes", ""), field="Ghi chú")
    if error:
        return error

    branch = request.branch_membership.branch
    membership = (
        BranchMembership.objects.select_related("user")
        .filter(user_id=staff_id, branch=branch)
        .first()
    )
    if membership is None:
        return JsonResponse({"error": "Nhân viên không thuộc chi nhánh của bạn."}, status=404)
    if not membership.user.is_active:
        return JsonResponse(
            {"error": "Nhân viên đã ngừng hoạt động, không thể cấu hình lương."}, status=400
        )

    with transaction.atomic():
        payroll = (
            EmployeePayroll.objects.select_for_update()
            .select_related("staff")
            .filter(branch=branch, staff_id=staff_id, period_month=period_month)
            .first()
        )
        if payroll is not None and payroll.status in (
            EmployeePayroll.Status.APPROVED,
            EmployeePayroll.Status.PAID,
        ):
            return JsonResponse(
                {"error": "Bản ghi lương đã chốt duyệt hoặc đã thanh toán, không thể chỉnh sửa."},
                status=409,
            )
        if payroll is None:
            created = True
            payroll = EmployeePayroll.objects.create(
                branch=branch,
                staff_id=staff_id,
                period_month=period_month,
                base_salary=base_salary,
                allowance=allowance,
                deduction=deduction,
                net_salary=net_salary,
                notes=notes,
                status=EmployeePayroll.Status.PENDING,
                created_by=request.user,
            )
        else:
            created = False
            payroll.base_salary = base_salary
            payroll.allowance = allowance
            payroll.deduction = deduction
            payroll.net_salary = net_salary
            payroll.notes = notes
            payroll.save()

    payroll = EmployeePayroll.objects.select_related("staff").get(pk=payroll.pk)
    result = _payroll_payload(payroll)
    result["is_existing"] = not created
    return JsonResponse({"ok": True, "created": created, "payroll": result})


PAYROLL_TRANSITIONS = {
    EmployeePayroll.Status.PENDING: (
        EmployeePayroll.Status.APPROVED,
        EmployeePayroll.Status.REJECTED,
    ),
    EmployeePayroll.Status.APPROVED: (
        EmployeePayroll.Status.PAID,
        EmployeePayroll.Status.REJECTED,
    ),
    EmployeePayroll.Status.REJECTED: (
        EmployeePayroll.Status.PENDING,
    ),
    EmployeePayroll.Status.PAID: (),
}


@require_http_methods(["PATCH"])
@branch_api
def branch_payroll_change_status(request, payroll_id):
    """Đổi trạng thái lương: chốt duyệt / thanh toán / từ chối (chỉ branch_admin)."""
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được đổi trạng thái lương."}, status=403)

    payload, error_response = parse_json(request)
    if error_response:
        return error_response

    new_status = payload.get("status")
    if new_status not in EmployeePayroll.Status.values:
        return JsonResponse({"error": "Trạng thái không hợp lệ."}, status=400)

    notes_provided = "notes" in payload
    notes = None
    if notes_provided:
        notes, error = clean_note(payload.get("notes"), field="Ghi chú")
        if error:
            return error

    branch = request.branch_membership.branch
    with transaction.atomic():
        payroll = (
            EmployeePayroll.objects.select_for_update()
            .select_related("staff")
            .filter(id=payroll_id, branch=branch)
            .first()
        )
        if payroll is None:
            return JsonResponse({"error": "Bản ghi lương không tồn tại."}, status=404)

        if new_status != payroll.status:
            allowed = PAYROLL_TRANSITIONS.get(payroll.status, ())
            if new_status not in allowed:
                return JsonResponse(
                    {
                        "error": (
                            f"Không thể chuyển trạng thái lương từ "
                            f"'{payroll.get_status_display()}' sang "
                            f"'{EmployeePayroll.Status(new_status).label}'."
                        )
                    },
                    status=409,
                )

            now = timezone.now()
            update_fields = ["status", "updated_at"]
            if new_status == EmployeePayroll.Status.APPROVED:
                payroll.approved_by = request.user
                payroll.approved_at = now
                update_fields.extend(["approved_by", "approved_at"])
            elif new_status == EmployeePayroll.Status.PAID:
                payroll.paid_by = request.user
                payroll.paid_at = now
                update_fields.extend(["paid_by", "paid_at"])
            elif new_status == EmployeePayroll.Status.REJECTED:
                payroll.approved_by = None
                payroll.approved_at = None
                payroll.paid_by = None
                payroll.paid_at = None
                update_fields.extend(
                    ["approved_by", "approved_at", "paid_by", "paid_at"]
                )
            elif new_status == EmployeePayroll.Status.PENDING:
                # Quay lại chờ duyệt từ trạng thái bị từ chối: xóa dấu vết duyệt/trả cũ
                payroll.approved_by = None
                payroll.approved_at = None
                payroll.paid_by = None
                payroll.paid_at = None
                update_fields.extend(
                    ["approved_by", "approved_at", "paid_by", "paid_at"]
                )
            payroll.status = new_status
            if notes_provided:
                payroll.notes = notes
                update_fields.append("notes")
            payroll.save(update_fields=tuple(update_fields))
        elif notes_provided:
            payroll.notes = notes
            payroll.save(update_fields=("notes", "updated_at"))

    payroll = EmployeePayroll.objects.select_related("staff").get(pk=payroll.pk)
    return JsonResponse({"ok": True, "payroll": _payroll_payload(payroll)})


@require_http_methods(["GET"])
@branch_api
def branch_payroll_export_csv(request):
    """Xuất CSV lương tháng (chỉ branch_admin)."""
    if request.user.role != "branch_admin":
        return JsonResponse({"error": "Chỉ quản trị chi nhánh mới được xuất CSV."}, status=403)

    branch = request.branch_membership.branch
    period_month, error = _resolve_payroll_period(request.GET.get("period"))
    if error:
        return error

    # Lấy tất cả nhân viên đang hoạt động của chi nhánh
    memberships = (
        BranchMembership.objects.filter(branch=branch, user__is_active=True)
        .select_related("user", "salary")
        .order_by("user__username")
    )
    payrolls = EmployeePayroll.objects.filter(
        branch=branch, period_month=period_month
    ).select_related("staff")
    payroll_map = {p.staff_id: p for p in payrolls}

    import csv
    from django.http import HttpResponse

    response = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    response["Content-Disposition"] = (
        f'attachment; filename="payroll_branch{branch.pk}_{period_month.strftime("%Y%m")}.csv"'
    )

    writer = csv.writer(response)
    writer.writerow([
        "STT", "Nhân viên", "Vai trò", "Lương cơ bản", "Phụ cấp/Thưởng",
        "Khấu trừ", "Thực lĩnh", "Trạng thái", "Ghi chú",
    ])

    for i, m in enumerate(memberships, 1):
        user = m.user
        payroll = payroll_map.get(user.id)
        if payroll:
            base = payroll.base_salary
            allowance = payroll.allowance
            deduction = payroll.deduction
            net = payroll.net_salary
            status = payroll.get_status_display()
            notes = payroll.notes
        else:
            salary = _get_membership_salary(m)
            base = salary.base_salary if salary else Decimal("0")
            allowance = salary.allowance if salary else Decimal("0")
            deduction = salary.deduction if salary else Decimal("0")
            net = base + allowance - deduction
            status = "Chờ duyệt"
            notes = ""

        writer.writerow([
            i,
            user.get_full_name() or user.username,
            user.get_role_display(),
            f"{base:,}",
            f"{allowance:,}",
            f"{deduction:,}",
            f"{net:,}",
            status,
            notes,
        ])

    return response
