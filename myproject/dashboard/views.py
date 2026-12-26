from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.shortcuts import render, redirect
from django.urls import reverse
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.contrib.auth import authenticate, login, logout
from django.views.decorators.http import require_http_methods
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal
import json

from accounts.models import BranchMembership, User, EmployeeSalary
from branches.models import Branch, Ingredient
from orders.models import (
    Order,
    OrderItem,
    ProductIngredient,
    DispatchLog,
    PaymentTransaction,
    DineInOrder,
    DineInPaymentTransaction,
)

User = get_user_model()

MAX_MONEY = Decimal("999999999999")
PRORATE_BASE_DAYS = Decimal("30")


def _parse_days(value, default=7, allowed=(7, 14)):
    try:
        days = int(value)
    except (TypeError, ValueError):
        return default
    return days if days in allowed else default


def _parse_id(value):
    """Chuyển value thành số nguyên dương; trả None nếu không hợp lệ."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 < value <= 2147483647 else None
    if isinstance(value, str):
        raw = value.strip()
        if not raw or not raw.isascii() or not raw.isdigit():
            return None
        number = int(raw)
        return number if 0 < number <= 2147483647 else None
    return None


def _parse_non_negative_int(value):
    """Chuyển value thành số nguyên không âm; trả None nếu không hợp lệ."""
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    if number < 0 or Decimal(number) > MAX_MONEY:
        return None
    return number


def _clean_notes(value, field="Ghi chú", max_length=500):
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


def _get_membership_salary(membership):
    """Lấy EmployeeSalary của membership nếu có; không ném lỗi khi chưa cấu hình."""
    try:
        return membership.salary
    except EmployeeSalary.DoesNotExist:
        return None


def _short_branch_name(name):
    if name.startswith("Miêu Quán "):
        return name[len("Miêu Quán "):]
    return name


def _online_paid_filter():
    """Đơn online được ghi nhận doanh thu: COD hoặc QR đã thanh toán."""
    return Q(payment_method=Order.PaymentMethod.CASH) | Q(
        payment_status=Order.PaymentStatus.PAID
    )


@login_required
def branch_admin_dashboard(request):
    if request.user.role not in ['branch_admin', 'branch_staff', 'delivery']:
        raise PermissionDenied
    try:
        membership = BranchMembership.objects.select_related('branch').get(user=request.user)
    except BranchMembership.DoesNotExist:
        raise PermissionDenied

    branch_name = membership.branch.name
    if branch_name.startswith('Miêu Quán '):
        branch_name = branch_name[len('Miêu Quán '):]
    return render(request, 'branch_staff/branch.html', {
        'branch_name': branch_name,
        'can_toggle_accepting_orders': request.user.role == 'branch_admin',
        'user_role': request.user.role,
    })


@login_required
def system_admin_dashboard(request):
    if request.user.role != 'super_admin':
        raise PermissionDenied
    return render(request, 'super_admin/admin.html')


def login_view(request):
    error = ''
    account_hint_url = ''
    account_hint_label = ''
    if request.method == 'POST':
        identifier = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        user = authenticate(request, username=identifier, password=password)
        if user is None and identifier:
            # Chấp nhận đăng nhập bằng username khác hoa/thường hoặc bằng email
            # (kể cả Gmail, không phân biệt hoa/thường).
            candidate_usernames = []
            same_name = (
                User.objects.filter(username__iexact=identifier)
                .values_list('username', flat=True)
                .first()
            )
            if same_name:
                candidate_usernames.append(same_name)
            for email_username in User.objects.filter(
                email__iexact=identifier
            ).values_list('username', flat=True):
                if email_username not in candidate_usernames:
                    candidate_usernames.append(email_username)
            for candidate_username in candidate_usernames:
                if candidate_username == identifier:
                    continue
                user = authenticate(
                    request, username=candidate_username, password=password,
                )
                if user is not None:
                    break
        if user is not None and user.is_active:
            if user.role in ['branch_admin', 'branch_staff', 'delivery', 'super_admin']:
                login(request, user)
                if user.role in ['branch_admin', 'branch_staff', 'delivery']:
                    return redirect('branch_admin_dashboard')
                return redirect('system_admin_dashboard')
            if user.role == 'customer':
                error = 'Đây là tài khoản khách hàng. Vui lòng đăng nhập tại trang đặt món.'
                account_hint_url = reverse('customer_signin_signup')
                account_hint_label = 'Đến trang đăng nhập khách hàng'
            else:
                error = 'Tài khoản không có quyền quản trị.'
        else:
            error = 'Tên đăng nhập, email hoặc mật khẩu không đúng.'
    return render(request, 'dashboard/login.html', {
        'error': error,
        'account_hint_url': account_hint_url,
        'account_hint_label': account_hint_label,
    })


@login_required
def employee_list(request):
    if request.user.role != 'branch_admin':
        raise PermissionDenied
    try:
        membership = BranchMembership.objects.select_related('branch').get(user=request.user)
    except BranchMembership.DoesNotExist:
        raise PermissionDenied

    employees = User.objects.filter(branch_membership__branch=membership.branch, role='branch_staff').order_by('username')
    return render(request, 'dashboard/employee_list.html', {'employees': employees, 'branch': membership.branch})


def logout_view(request):
    logout(request)
    return redirect('login')


PAGE_CONFIG = {
    'home': ('prototype/pages/home.html', 'customer'),
    'menu': ('prototype/pages/menu.html', 'customer'),
    'dish': ('prototype/pages/dish.html', 'customer'),
    'cart': ('prototype/pages/cart.html', 'customer'),
    'checkout': ('prototype/pages/checkout.html', 'customer'),
    'orders': ('prototype/pages/orders.html', 'customer'),
    'offers': ('prototype/pages/offers.html', 'customer'),
    'account': ('prototype/pages/account.html', 'customer'),
    'b-dash': ('prototype/pages/b_dash.html', 'branch_admin'),
    'b-orders': ('prototype/pages/b_orders.html', 'branch_admin'),
    'b-menu': ('prototype/pages/b_menu.html', 'branch_admin'),
    'b-inv': ('prototype/pages/b_inv.html', 'branch_admin'),
    'b-ship': ('prototype/pages/b_ship.html', 'branch_staff'),
    'a-ctrl': ('prototype/pages/a_ctrl.html', 'super_admin'),
    'a-disp': ('prototype/pages/a_disp.html', 'super_admin'),
    'a-br': ('prototype/pages/a_br.html', 'super_admin'),
    'a-prod': ('prototype/pages/a_prod.html', 'super_admin'),
    'a-ord': ('prototype/pages/a_ord.html', 'super_admin'),
    'a-usr': ('prototype/pages/a_usr.html', 'super_admin'),
    'a-rep': ('prototype/pages/a_rep.html', 'super_admin'),
    'a-cfg': ('prototype/pages/a_cfg.html', 'super_admin'),
}


@login_required
def prototype_page(request, page_key):
    config = PAGE_CONFIG.get(page_key)
    if config is None:
        raise Http404('Không tìm thấy trang')
    template_name, page_group = config
    allowed_roles = {
        'customer': [],
        'branch_admin': ['branch_admin'],
        'branch_staff': ['branch_staff', 'branch_admin'],
        'super_admin': ['super_admin'],
    }
    if page_group != 'customer':
        if request.user.role not in allowed_roles[page_group]:
            raise PermissionDenied
    return render(request, template_name, {'page_key': page_key, 'page_group': page_group})


# ================= API CHO ADMIN TỔNG =================

@login_required
@require_http_methods(["GET", "PATCH"])
def api_admin_branches(request):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Permission denied"}, status=403)

    active_statuses = [
        Order.Status.PENDING, Order.Status.CONFIRMED, Order.Status.PREPARING,
        Order.Status.READY, Order.Status.DELIVERING,
    ]

    if request.method == "GET":
        data = []
        data.append({
            "id": "ALL", "name": "Hộp chung (Chờ điều phối)", "address": "Toàn hệ thống",
            "is_active": True, "is_accepting_orders": True, "max_capacity": 0,
            "active_orders": 0, "phone": "N/A", "staff_count": 0, "lat": 0, "lng": 0
        })

        branches = Branch.objects.annotate(
            active_orders_count=Count(
                "orders",
                filter=Q(orders__status__in=active_statuses),
                distinct=True,
            ),
            active_staff_count=Count(
                "members",
                filter=Q(members__user__is_active=True),
                distinct=True,
            ),
        ).order_by('id')
        for b in branches:
            data.append({
                "id": str(b.id), "name": _short_branch_name(b.name), "address": b.address,
                "is_active": b.is_active, "is_accepting_orders": b.is_accepting_orders,
                "max_capacity": b.max_capacity, "active_orders": b.active_orders_count,
                "phone": b.phone or "Chưa có", "staff_count": b.active_staff_count,
                "lat": float(b.latitude) if b.latitude is not None else None,
                "lng": float(b.longitude) if b.longitude is not None else None,
            })
        return JsonResponse({"branches": data})

    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Dữ liệu gửi lên không hợp lệ."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Dữ liệu gửi lên phải có dạng đối tượng."}, status=400)

    branch_id = payload.get("branch_id")
    if branch_id == "ALL":
        return JsonResponse({"error": "Không thể sửa hộp chung"}, status=400)
    branch_pk = _parse_id(branch_id)
    if branch_pk is None:
        return JsonResponse({"error": "Chi nhánh không hợp lệ."}, status=400)

    update_fields = []
    new_is_active = None
    new_accepting = None
    if "is_active" in payload:
        if not isinstance(payload["is_active"], bool):
            return JsonResponse({"error": "Trạng thái hoạt động phải là true hoặc false."}, status=400)
        new_is_active = payload["is_active"]
        update_fields.append("is_active")
    if "is_accepting_orders" in payload:
        if not isinstance(payload["is_accepting_orders"], bool):
            return JsonResponse({"error": "Trạng thái nhận đơn phải là true hoặc false."}, status=400)
        new_accepting = payload["is_accepting_orders"]
        update_fields.append("is_accepting_orders")
    if not update_fields:
        return JsonResponse({"error": "Không có dữ liệu cần cập nhật."}, status=400)

    branch = Branch.objects.filter(pk=branch_pk).first()
    if branch is None:
        return JsonResponse({"error": "Chi nhánh không tồn tại."}, status=404)
    if new_is_active is not None:
        branch.is_active = new_is_active
    if new_accepting is not None:
        branch.is_accepting_orders = new_accepting
    branch.save(update_fields=tuple(update_fields))
    return JsonResponse({"success": True})


@login_required
@require_http_methods(["GET", "PATCH"])
def api_admin_users(request):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Permission denied"}, status=403)

    if request.method == "GET":
        users = User.objects.select_related('branch_membership__branch').all().order_by('id')
        data = []
        role_map = {
            'customer': 'Khách hàng', 'branch_staff': 'Nhân viên chi nhánh',
            'delivery': 'Giao hàng', 'branch_admin': 'Quản trị chi nhánh', 'super_admin': 'Quản trị tổng'
        }
        for u in users:
            branch_name = "—"
            try:
                membership = u.branch_membership
            except BranchMembership.DoesNotExist:
                membership = None
            if membership is not None:
                branch_name = _short_branch_name(membership.branch.name)
            data.append({
                "id": str(u.id), "full_name": u.get_full_name() or u.username,
                "role": role_map.get(u.role, u.role), "branch": branch_name,
                "email": u.email or "Chưa có email", "is_active": u.is_active,
                "date_joined": u.date_joined.strftime('%d.%m.%Y')
            })
        return JsonResponse({"users": data})

    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Dữ liệu gửi lên không hợp lệ."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Dữ liệu gửi lên phải có dạng đối tượng."}, status=400)

    user_pk = _parse_id(payload.get("user_id"))
    if user_pk is None:
        return JsonResponse({"error": "Người dùng không hợp lệ."}, status=400)
    if "is_active" not in payload:
        return JsonResponse({"error": "Không có dữ liệu cần cập nhật."}, status=400)
    if not isinstance(payload["is_active"], bool):
        return JsonResponse({"error": "Trạng thái hoạt động phải là true hoặc false."}, status=400)

    user = User.objects.filter(pk=user_pk).first()
    if user is None:
        return JsonResponse({"error": "Không tìm thấy người dùng."}, status=404)
    if not payload["is_active"]:
        if user.pk == request.user.pk:
            return JsonResponse(
                {"error": "Không thể tự khóa tài khoản của chính mình."}, status=400
            )
        if user.role == "super_admin" and not (
            User.objects.filter(role="super_admin", is_active=True)
            .exclude(pk=user.pk)
            .exists()
        ):
            return JsonResponse(
                {"error": "Không thể khóa quản trị tổng cuối cùng."}, status=400
            )
    user.is_active = payload["is_active"]
    user.save(update_fields=("is_active",))
    return JsonResponse({"success": True})


@login_required
@require_http_methods(["GET"])
def api_admin_orders(request):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Permission denied"}, status=403)
    
    status_map = {
        'pending': 0, 'confirmed': 1, 'preparing': 2, 'ready': 3,
        'delivering': 4, 'completed': 5, 'cancelled': -1
    }
    pay_map = {'cod': 'Tiền mặt', 'qr': 'Chuyển khoản'}
    
    orders_qs = Order.objects.all().select_related('customer', 'branch', 'shipper').prefetch_related('items', 'dispatch_logs').order_by('-created_at')[:100]
    
    data = []
    now = timezone.now()
    for o in orders_qs:
        items_data = [[item.product_code, item.quantity] for item in o.items.all()]
        st = status_map.get(o.status, 0)
        ago = max(0, int((now - o.created_at).total_seconds() / 60))
        
        snap = []
        for log in o.dispatch_logs.all():
            snap.append({
                "id": str(log.chosen_branch.id) if log.chosen_branch else "",
                "ok": True,
                "score": float(log.score) if log.score is not None else None,
                "dist": float(log.distance_km) if log.distance_km is not None else None,
                "why": log.reason
            })
        audit = [{"t": o.created_at.strftime('%H:%M'), "who": "Khách hàng", "ev": "Đặt đơn " + o.code}]
        if o.accepted_at:
            audit.append({"t": o.accepted_at.strftime('%H:%M'), "who": "Chi nhánh", "ev": "Đã xác nhận đơn"})

        data.append({
            "no": o.code, "cust": o.customer.get_full_name() or o.customer.username,
            "tel": o.recipient_phone, "br": str(o.branch.id) if o.branch else "ALL",
            "items": items_data, "st": st, "pay": pay_map.get(o.payment_method, o.payment_method),
            "ps": "Đã thanh toán" if o.payment_status == 'paid' else "Chờ thanh toán",
            "t": o.created_at.strftime('%H:%M'), "ago": ago,
            "lat": float(o.delivery_lat) if o.delivery_lat is not None else None,
            "lng": float(o.delivery_lng) if o.delivery_lng is not None else None,
            "address": o.delivery_address,
            "sub": o.subtotal, "fee": o.delivery_fee, "total": o.total,
            "note": o.note, "ship": o.shipper.username if o.shipper else None,
            "snap": snap, "audit": audit
        })
    return JsonResponse({"orders": data})


@login_required
@require_http_methods(["GET"])
def api_admin_overview(request):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Permission denied"}, status=403)

    today = timezone.localdate()
    first_day = today - timedelta(days=6)
    active_statuses = [
        Order.Status.PENDING,
        Order.Status.CONFIRMED,
        Order.Status.PREPARING,
        Order.Status.READY,
        Order.Status.DELIVERING,
    ]

    today_orders = Order.objects.filter(created_at__date=today)
    today_dine_in_orders = DineInOrder.objects.filter(created_at__date=today)
    completed_today = today_orders.filter(status=Order.Status.COMPLETED).filter(
        _online_paid_filter()
    )
    completed_dine_in_today = today_dine_in_orders.filter(
        status=DineInOrder.Status.COMPLETED,
        payment_status=DineInOrder.PaymentStatus.PAID,
    )
    active_orders = Order.objects.filter(status__in=active_statuses)
    active_dine_in_orders = DineInOrder.objects.filter(status__in=(
        DineInOrder.Status.PENDING,
        DineInOrder.Status.PREPARING,
        DineInOrder.Status.SERVED,
    ))

    series = {
        (first_day + timedelta(days=offset)).isoformat(): {"revenue": 0, "orders": 0}
        for offset in range(7)
    }
    period_orders = Order.objects.filter(
        created_at__date__gte=first_day,
        created_at__date__lte=today,
    ).values("created_at", "total", "status", "payment_method", "payment_status")
    for order in period_orders:
        order_date = timezone.localtime(order["created_at"]).date().isoformat()
        if order_date not in series:
            continue
        series[order_date]["orders"] += 1
        is_paid = (
            order["payment_method"] == Order.PaymentMethod.CASH
            or order["payment_status"] == Order.PaymentStatus.PAID
        )
        if order["status"] == Order.Status.COMPLETED and is_paid:
            series[order_date]["revenue"] += order["total"]

    period_dine_in_orders = DineInOrder.objects.filter(
        created_at__date__gte=first_day,
        created_at__date__lte=today,
    ).values("created_at", "total", "status", "payment_status")
    for order in period_dine_in_orders:
        order_date = timezone.localtime(order["created_at"]).date().isoformat()
        if order_date not in series:
            continue
        series[order_date]["orders"] += 1
        if (
            order["status"] == DineInOrder.Status.COMPLETED
            and order["payment_status"] == DineInOrder.PaymentStatus.PAID
        ):
            series[order_date]["revenue"] += order["total"]

    branches = Branch.objects.annotate(
        staff_count=Count(
            "members",
            filter=Q(members__user__is_active=True),
            distinct=True,
        ),
        orders_today=Count(
            "orders",
            filter=Q(orders__created_at__date=today),
            distinct=True,
        ),
        active_orders=Count(
            "orders",
            filter=Q(orders__status__in=active_statuses),
            distinct=True,
        ),
        dine_in_orders_today=Count(
            "dine_in_orders",
            filter=Q(dine_in_orders__created_at__date=today),
            distinct=True,
        ),
        active_dine_in_orders=Count(
            "dine_in_orders",
            filter=Q(dine_in_orders__status__in=(
                DineInOrder.Status.PENDING,
                DineInOrder.Status.PREPARING,
                DineInOrder.Status.SERVED,
            )),
            distinct=True,
        ),
    ).order_by("id")
    branch_data = []
    for branch in branches:
        name = branch.name
        if name.startswith("Miêu Quán "):
            name = name[len("Miêu Quán "):]
        branch_data.append({
            "id": str(branch.id),
            "name": name,
            "is_active": branch.is_active,
            "is_accepting_orders": branch.is_accepting_orders,
            "max_capacity": branch.max_capacity,
            "staff_count": branch.staff_count,
            "orders_today": branch.orders_today + branch.dine_in_orders_today,
            "active_orders": branch.active_orders + branch.active_dine_in_orders,
        })

    status_map = {
        Order.Status.PENDING: 0,
        Order.Status.CONFIRMED: 1,
        Order.Status.PREPARING: 2,
        Order.Status.READY: 3,
        Order.Status.DELIVERING: 4,
        Order.Status.COMPLETED: 5,
        Order.Status.CANCELLED: -1,
    }
    recent_entries = []
    orders = Order.objects.select_related("customer", "branch").prefetch_related("items").order_by("-created_at")[:10]
    for order in orders:
        branch_name = "Chưa gán"
        if order.branch:
            branch_name = order.branch.name
            if branch_name.startswith("Miêu Quán "):
                branch_name = branch_name[len("Miêu Quán "):]
        recent_entries.append((order.created_at, {
            "type": "Đơn online",
            "code": order.code,
            "created_at": timezone.localtime(order.created_at).strftime("%H:%M %d/%m/%Y"),
            "customer": order.customer.get_full_name() or order.customer.username,
            "branch": branch_name,
            "items": [f"{item.product_name} × {item.quantity}" for item in order.items.all()],
            "total": order.total,
            "payment_method": order.get_payment_method_display(),
            "payment_status": order.get_payment_status_display(),
            "status": status_map.get(order.status, 0),
        }))

    dine_in_status = {
        DineInOrder.Status.PENDING: (0, "Mới nhận", "warn"),
        DineInOrder.Status.PREPARING: (2, "Đang chuẩn bị", "terra"),
        DineInOrder.Status.SERVED: (3, "Đã phục vụ", "ok"),
        DineInOrder.Status.COMPLETED: (5, "Hoàn thành", "mute"),
        DineInOrder.Status.CANCELLED: (-1, "Đã hủy", "bad"),
    }
    dine_in_orders = (
        DineInOrder.objects.select_related("branch", "table")
        .prefetch_related("items")
        .order_by("-created_at")[:10]
    )
    for order in dine_in_orders:
        branch_name = order.branch.name
        if branch_name.startswith("Miêu Quán "):
            branch_name = branch_name[len("Miêu Quán "):]
        status, status_label, status_class = dine_in_status.get(
            order.status, (0, order.get_status_display(), "warn")
        )
        recent_entries.append((order.created_at, {
            "type": "Tại bàn",
            "code": f"DIN-{order.pk}",
            "created_at": timezone.localtime(order.created_at).strftime("%H:%M %d/%m/%Y"),
            "customer": order.table.name,
            "branch": branch_name,
            "items": [f"{item.product_name} × {item.quantity}" for item in order.items.all()],
            "total": order.total,
            "payment_method": order.get_payment_method_display() or "Chưa chọn",
            "payment_status": order.get_payment_status_display(),
            "status": status,
            "status_label": status_label,
            "status_class": status_class,
        }))
    recent_orders = [entry for _, entry in sorted(
        recent_entries, key=lambda entry: entry[0], reverse=True
    )[:10]]

    return JsonResponse({
        "updated_at": timezone.localtime().strftime("%H:%M:%S"),
        "today": {
            "orders": today_orders.count() + today_dine_in_orders.count(),
            "active_orders": active_orders.count() + active_dine_in_orders.count(),
            "completed_orders": completed_today.count() + completed_dine_in_today.count(),
            "revenue": (
                (completed_today.aggregate(total=Sum("total"))["total"] or 0)
                + (completed_dine_in_today.aggregate(total=Sum("total"))["total"] or 0)
            ),
        },
        "branches": branch_data,
        "series": [
            {"date": date, "revenue": values["revenue"], "orders": values["orders"]}
            for date, values in series.items()
        ],
        "recent_orders": recent_orders,
    })


@login_required
@require_http_methods(["GET"])
def api_admin_reports(request):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Permission denied"}, status=403)

    days = _parse_days(request.GET.get("days"), default=7, allowed=(7, 14))

    today = timezone.localdate()
    first_day = today - timedelta(days=days - 1)
    date_range = (first_day, today)
    series = {
        (first_day + timedelta(days=offset)).isoformat(): {
            "completed_orders": 0,
            "order_value": 0,
            "paid_transactions": 0,
            "paid_amount": 0,
        }
        for offset in range(days)
    }

    branch_values = {}
    for branch in Branch.objects.all().order_by("id"):
        name = branch.name
        if name.startswith("Miêu Quán "):
            name = name[len("Miêu Quán "):]
        branch_values[str(branch.id)] = {
            "id": str(branch.id),
            "name": name,
            "order_value": 0,
            "completed_orders": 0,
            "daily": [0 for _ in range(days)],
        }

    def add_completed_order(timestamp, total, branch_id):
        local_order_date = timezone.localtime(timestamp).date()
        order_date = local_order_date.isoformat()
        date_index = (local_order_date - first_day).days
        if order_date not in series or date_index < 0 or date_index >= days:
            return
        series[order_date]["completed_orders"] += 1
        series[order_date]["order_value"] += total
        branch_key = str(branch_id) if branch_id else "unassigned"
        if branch_key not in branch_values:
            branch_values[branch_key] = {
                "id": branch_key,
                "name": "Chưa gán chi nhánh",
                "order_value": 0,
                "completed_orders": 0,
                "daily": [0 for _ in range(days)],
            }
        branch_values[branch_key]["order_value"] += total
        branch_values[branch_key]["completed_orders"] += 1
        branch_values[branch_key]["daily"][date_index] += total

    completed_orders = Order.objects.filter(
        status=Order.Status.COMPLETED,
        created_at__date__range=date_range,
    ).filter(_online_paid_filter()).values("created_at", "total", "branch_id")
    for order in completed_orders:
        add_completed_order(order["created_at"], order["total"], order["branch_id"])

    completed_dine_in_orders = DineInOrder.objects.filter(
        status=DineInOrder.Status.COMPLETED,
        payment_status=DineInOrder.PaymentStatus.PAID,
        updated_at__date__range=date_range,
    ).values("updated_at", "total", "branch_id")
    for order in completed_dine_in_orders:
        add_completed_order(order["updated_at"], order["total"], order["branch_id"])

    payment_methods = {}

    def add_paid_payment(paid_at, amount, method_key, method_label):
        payment_date = timezone.localtime(paid_at).date().isoformat()
        if payment_date not in series:
            return
        series[payment_date]["paid_transactions"] += 1
        series[payment_date]["paid_amount"] += amount
        method = payment_methods.setdefault(method_key, {
            "code": method_key,
            "name": method_label,
            "count": 0,
            "amount": 0,
        })
        method["count"] += 1
        method["amount"] += amount

    paid_transactions = PaymentTransaction.objects.filter(
        status=PaymentTransaction.Status.PAID,
        paid_at__date__range=date_range,
    ).select_related("order")
    for payment in paid_transactions:
        add_paid_payment(
            payment.paid_at,
            payment.amount,
            payment.order.payment_method,
            payment.order.get_payment_method_display(),
        )

    paid_dine_in_transactions = DineInPaymentTransaction.objects.filter(
        status=DineInPaymentTransaction.Status.PAID,
        paid_at__date__range=date_range,
    ).select_related("table__branch").prefetch_related("orders")
    for payment in paid_dine_in_transactions:
        dine_in_order = next(iter(payment.orders.all()), None)
        method_code = (dine_in_order.payment_method if dine_in_order else "") or DineInOrder.PaymentMethod.QR
        method_label = (dine_in_order.get_payment_method_display() if dine_in_order else "") or "Quét QR"
        add_paid_payment(
            payment.paid_at,
            payment.amount,
            "dine-in:" + method_code,
            method_label + " · tại bàn",
        )

    transaction_scope = PaymentTransaction.objects.filter(
        status=PaymentTransaction.Status.PAID,
    ).filter(
        Q(created_at__date__range=date_range) | Q(paid_at__date__range=date_range)
    ).select_related("order", "order__branch").order_by("-created_at")
    transactions = []
    for payment in transaction_scope:
        branch_name = "Chưa gán chi nhánh"
        if payment.order.branch:
            branch_name = payment.order.branch.name
            if branch_name.startswith("Miêu Quán "):
                branch_name = branch_name[len("Miêu Quán "):]
        transactions.append({
            "record_type": "Giao dịch online",
            "invoice_number": payment.invoice_number,
            "provider_transaction_id": payment.provider_transaction_id,
            "order_code": payment.order.code,
            "branch": branch_name,
            "payment_method": payment.order.get_payment_method_display(),
            "payment_method_code": payment.order.payment_method,
            "amount": payment.amount,
            "status": payment.get_status_display(),
            "order_status": payment.order.get_status_display(),
            "created_at": timezone.localtime(payment.created_at).strftime("%H:%M %d/%m/%Y"),
            "paid_at": timezone.localtime(payment.paid_at).strftime("%H:%M %d/%m/%Y") if payment.paid_at else "",
            "sort_created_at": payment.created_at.isoformat(),
        })

    # Reserved value for the delivery-failure status planned in the shipper workflow.
    delivery_failed_status = "delivery_failed"
    online_orders_without_paid_payment_record = Order.objects.filter(
        created_at__date__range=date_range,
    ).filter(
        Q(payment_status=Order.PaymentStatus.PAID) | Q(status=delivery_failed_status)
    ).exclude(
        payment_transactions__status=PaymentTransaction.Status.PAID
    ).select_related("branch").order_by("-created_at")
    for order in online_orders_without_paid_payment_record:
        branch_name = "Chưa gán chi nhánh"
        if order.branch:
            branch_name = order.branch.name
            if branch_name.startswith("Miêu Quán "):
                branch_name = branch_name[len("Miêu Quán "):]
        is_delivery_failed = order.status == delivery_failed_status
        payment_status = "Giao không thành công" if is_delivery_failed else order.get_payment_status_display()
        transactions.append({
            "record_type": "Đơn giao không thành công" if is_delivery_failed else "Đơn online",
            "invoice_number": "",
            "provider_transaction_id": "",
            "order_code": order.code,
            "branch": branch_name,
            "payment_method": order.get_payment_method_display(),
            "payment_method_code": order.payment_method,
            "amount": order.total,
            "status": payment_status,
            "order_status": order.get_status_display(),
            "created_at": timezone.localtime(order.created_at).strftime("%H:%M %d/%m/%Y"),
            "paid_at": "",
            "sort_created_at": order.created_at.isoformat(),
        })

    dine_in_transaction_scope = DineInPaymentTransaction.objects.filter(
        status=DineInPaymentTransaction.Status.PAID,
    ).filter(
        Q(created_at__date__range=date_range) | Q(paid_at__date__range=date_range)
    ).select_related("table__branch").prefetch_related("orders").order_by("-created_at")
    for payment in dine_in_transaction_scope:
        dine_in_orders = list(payment.orders.all())
        method_order = dine_in_orders[0] if dine_in_orders else None
        method_label = (method_order.get_payment_method_display() if method_order else "") or "Thanh toán tại bàn"
        order_refs = ", ".join("#" + str(order.pk) for order in dine_in_orders)
        order_label = "Tại bàn " + payment.table.name
        if order_refs:
            order_label += " · đơn " + order_refs
        branch_name = payment.table.branch.name
        if branch_name.startswith("Miêu Quán "):
            branch_name = branch_name[len("Miêu Quán "):]
        transactions.append({
            "record_type": "Giao dịch tại bàn",
            "invoice_number": payment.invoice_number,
            "provider_transaction_id": payment.provider_transaction_id,
            "order_code": order_label,
            "branch": branch_name,
            "payment_method": method_label + " · tại bàn",
            "payment_method_code": "dine-in:" + ((method_order.payment_method if method_order else "") or ""),
            "amount": payment.amount,
            "status": payment.get_status_display(),
            "order_status": "",
            "created_at": timezone.localtime(payment.created_at).strftime("%H:%M %d/%m/%Y"),
            "paid_at": timezone.localtime(payment.paid_at).strftime("%H:%M %d/%m/%Y") if payment.paid_at else "",
            "sort_created_at": payment.created_at.isoformat(),
        })

    transactions.sort(key=lambda row: row["sort_created_at"], reverse=True)
    for payment in transactions:
        payment.pop("sort_created_at", None)

    series_data = [
        {"date": date, **values}
        for date, values in series.items()
    ]
    return JsonResponse({
        "updated_at": timezone.localtime().strftime("%H:%M:%S"),
        "days": days,
        "summary": {
            "completed_orders": sum(row["completed_orders"] for row in series.values()),
            "order_value": sum(row["order_value"] for row in series.values()),
            "paid_transactions": sum(row["paid_transactions"] for row in series.values()),
            "paid_amount": sum(row["paid_amount"] for row in series.values()),
        },
        "series": series_data,
        "branches": sorted(branch_values.values(), key=lambda row: row["order_value"], reverse=True),
        "payment_methods": list(payment_methods.values()),
        "transactions": transactions,
    })


@login_required
@require_http_methods(["POST"])
def api_admin_reassign_order(request):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Permission denied"}, status=403)
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Dữ liệu gửi lên không hợp lệ."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Dữ liệu gửi lên phải có dạng đối tượng."}, status=400)

    order_code = payload.get("order_code")
    new_branch_id = payload.get("branch_id")
    if not isinstance(order_code, str) or not order_code.strip():
        return JsonResponse({"error": "Mã đơn hàng không hợp lệ."}, status=400)
    if new_branch_id == "ALL":
        return JsonResponse({"error": "Không thể chuyển về Hộp chung"}, status=400)
    branch_pk = _parse_id(new_branch_id)
    if branch_pk is None:
        return JsonResponse({"error": "Chi nhánh không hợp lệ."}, status=400)

    with transaction.atomic():
        order = Order.objects.select_for_update().filter(code=order_code.strip()).first()
        if order is None:
            return JsonResponse({"error": "Không tìm thấy đơn hàng."}, status=404)
        branch = Branch.objects.filter(pk=branch_pk).first()
        if branch is None:
            return JsonResponse({"error": "Không tìm thấy chi nhánh."}, status=404)
        order.branch = branch
        order.save(update_fields=("branch",))
        DispatchLog.objects.create(
            order=order, chosen_branch=branch, reason="manual",
            breakdown={"message": "Chuyển bếp thủ công bởi Quản trị"}
        )
    return JsonResponse({"success": True})


# ================= API: CHI TIẾT SỐ LIỆU TỪNG CHI NHÁNH =================

@login_required
@require_http_methods(["GET"])
def api_admin_branch_stats(request):
    """Thống kê chi tiết từng chi nhánh: doanh thu, chi phí, lợi nhuận, tải, chỉ số điều phối."""
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Permission denied"}, status=403)

    days = _parse_days(request.GET.get("days"), default=7, allowed=(7, 14))

    today = timezone.localdate()
    first_day = today - timedelta(days=days - 1)
    active_statuses = [
        Order.Status.PENDING, Order.Status.CONFIRMED, Order.Status.PREPARING,
        Order.Status.READY, Order.Status.DELIVERING,
    ]
    active_dine_in_statuses = (
        DineInOrder.Status.PENDING,
        DineInOrder.Status.PREPARING,
        DineInOrder.Status.SERVED,
    )

    all_branches = list(Branch.objects.all().order_by("id"))
    branch_ids = [b.pk for b in all_branches]

    # Lấy lương tất cả nhân viên tại các chi nhánh (chỉ cộng lương nhân viên đang hoạt động)
    monthly_salaries_by_branch = {}
    employee_rows = []
    memberships = BranchMembership.objects.select_related(
        'branch', 'user', 'salary'
    ).order_by('branch_id', 'user__username')
    for m in memberships:
        sal = _get_membership_salary(m)
        if m.user.is_active and sal:
            bid = str(m.branch_id)
            monthly_salaries_by_branch[bid] = (
                monthly_salaries_by_branch.get(bid, Decimal("0")) + sal.net_salary
            )
        employee_rows.append({
            "id": str(m.user.id),
            "full_name": m.user.get_full_name() or m.user.username,
            "role": dict(User.ROLE_CHOICES).get(m.user.role, m.user.role),
            "branch": str(m.branch.id),
            "branch_name": _short_branch_name(m.branch.name),
            "is_active": m.user.is_active,
            "email": m.user.email or "—",
            "base_salary": float(sal.base_salary) if sal else 0,
            "allowance": float(sal.allowance) if sal else 0,
            "deduction": float(sal.deduction) if sal else 0,
            "net_salary": float(sal.net_salary) if sal else 0,
            "updated_at": sal.updated_at.strftime("%d/%m/%Y %H:%M") if sal else "",
        })

    # Phân bổ lương tháng theo kỳ báo cáo (7/14 ngày): lương tháng × days / 30
    prorate_factor = Decimal(days) / PRORATE_BASE_DAYS
    allocated_salaries_by_branch = {
        bid: monthly * prorate_factor
        for bid, monthly in monthly_salaries_by_branch.items()
    }

    # Doanh thu: đơn online hoàn thành (đã thanh toán) + đơn tại bàn đã thu
    branch_revenue = {str(b.id): 0 for b in all_branches}
    branch_completed_orders = {str(b.id): 0 for b in all_branches}
    branch_daily_revenue = {str(b.id): [0 for _ in range(days)] for b in all_branches}

    paid_filter = _online_paid_filter()
    completed_orders = Order.objects.filter(
        status=Order.Status.COMPLETED,
        created_at__date__range=(first_day, today),
    ).filter(paid_filter).values("created_at", "total", "branch_id")
    for order in completed_orders:
        bid = str(order["branch_id"]) if order["branch_id"] else None
        if bid in branch_revenue:
            branch_revenue[bid] += order["total"]
            branch_completed_orders[bid] += 1
            local_date = timezone.localtime(order["created_at"]).date()
            idx = (local_date - first_day).days
            if 0 <= idx < days:
                branch_daily_revenue[bid][idx] += order["total"]

    completed_dine_in = DineInOrder.objects.filter(
        status=DineInOrder.Status.COMPLETED,
        payment_status=DineInOrder.PaymentStatus.PAID,
        updated_at__date__range=(first_day, today),
    ).values("updated_at", "total", "branch_id")
    for order in completed_dine_in:
        bid = str(order["branch_id"]) if order["branch_id"] else None
        if bid in branch_revenue:
            branch_revenue[bid] += order["total"]
            branch_completed_orders[bid] += 1
            local_date = timezone.localtime(order["updated_at"]).date()
            idx = (local_date - first_day).days
            if 0 <= idx < days:
                branch_daily_revenue[bid][idx] += order["total"]

    # COGS ước tính: đơn giá nguyên liệu (Ingredient.unit_price) × công thức món ăn
    # (ProductIngredient.quantity_per_portion) × số lượng món đã bán. Đơn vị VND.
    branch_cogs = {str(b.id): 0.0 for b in all_branches}
    recipes_by_product = {}
    for recipe in ProductIngredient.objects.all():
        recipes_by_product.setdefault(recipe.product_id, []).append(
            (recipe.ingredient_name.lower(), recipe.quantity_per_portion)
        )
    ingredient_prices = {}
    for branch_id, name, unit_price in Ingredient.objects.values_list(
        "branch_id", "name", "unit_price"
    ):
        if name:
            ingredient_prices[(branch_id, name.lower())] = float(unit_price or 0)

    def compute_order_cogs(order, branch_id):
        if branch_id is None:
            return 0.0
        total_cogs = 0.0
        for item in order.items.all():
            if not item.product_id:
                continue
            qty = item.quantity or 0
            if not qty:
                continue
            for ingredient_name, per_portion in recipes_by_product.get(item.product_id, ()):
                unit_price = ingredient_prices.get((branch_id, ingredient_name), 0)
                total_cogs += unit_price * float(per_portion) * qty
        return total_cogs

    completed_orders_full = Order.objects.filter(
        status=Order.Status.COMPLETED,
        created_at__date__range=(first_day, today),
    ).filter(paid_filter).prefetch_related("items")
    for order in completed_orders_full:
        bid = str(order.branch_id) if order.branch_id else None
        if bid in branch_cogs:
            branch_cogs[bid] += compute_order_cogs(order, order.branch_id)

    completed_dine_in_full = DineInOrder.objects.filter(
        status=DineInOrder.Status.COMPLETED,
        payment_status=DineInOrder.PaymentStatus.PAID,
        updated_at__date__range=(first_day, today),
    ).prefetch_related("items")
    for order in completed_dine_in_full:
        bid = str(order.branch_id) if order.branch_id else None
        if bid in branch_cogs:
            branch_cogs[bid] += compute_order_cogs(order, order.branch_id)

    # Chỉ số điều phối từ DispatchLog
    branch_dispatch_logs = {str(b.id): [] for b in all_branches}
    dispatch_logs = DispatchLog.objects.filter(
        created_at__date__range=(first_day, today),
    ).select_related("chosen_branch", "order").order_by("-created_at")
    for log in dispatch_logs:
        bid = str(log.chosen_branch.id) if log.chosen_branch else None
        if bid in branch_dispatch_logs:
            branch_dispatch_logs[bid].append({
                "order_code": log.order.code,
                "score": float(log.score) if log.score is not None else None,
                "distance_km": float(log.distance_km) if log.distance_km is not None else None,
                "reason": log.reason,
                "created_at": timezone.localtime(log.created_at).strftime("%d/%m/%Y %H:%M"),
            })

    # Các bộ đếm gom trước để tránh truy vấn N+1 theo từng chi nhánh
    staff_counts = dict(
        BranchMembership.objects.filter(user__is_active=True)
        .values("branch_id")
        .annotate(total=Count("id"))
        .values_list("branch_id", "total")
    )
    active_order_counts = dict(
        Order.objects.filter(branch_id__in=branch_ids, status__in=active_statuses)
        .values("branch_id")
        .annotate(total=Count("id"))
        .values_list("branch_id", "total")
    )
    active_dine_in_counts = dict(
        DineInOrder.objects.filter(
            branch_id__in=branch_ids, status__in=active_dine_in_statuses
        )
        .values("branch_id")
        .annotate(total=Count("id"))
        .values_list("branch_id", "total")
    )

    # Xây dựng danh sách chi nhánh với số liệu
    branches = []
    for b in all_branches:
        bid = str(b.id)
        name = _short_branch_name(b.name)

        revenue = float(branch_revenue.get(bid, 0))
        completed_orders_count = branch_completed_orders.get(bid, 0)
        cogs = float(branch_cogs.get(bid, 0))
        monthly_salary = float(monthly_salaries_by_branch.get(bid, Decimal("0")))
        allocated_salary = allocated_salaries_by_branch.get(bid, Decimal("0"))
        total_salary = float(allocated_salary.quantize(Decimal("1")))
        net_profit = revenue - cogs - total_salary

        # Tải
        active_orders = active_order_counts.get(b.pk, 0)
        active_dine_in = active_dine_in_counts.get(b.pk, 0)
        capacity = int(b.max_capacity or 0)
        load = active_orders + active_dine_in
        pct_load = round(load / capacity * 100) if capacity > 0 else 0

        # Điểm điều phối trung bình
        logs = branch_dispatch_logs.get(bid, [])
        scores = [l["score"] for l in logs if l["score"] is not None]
        avg_score = round(sum(scores) / len(scores), 1) if scores else None
        dispatch_count = len(logs)

        branches.append({
            "id": bid,
            "name": name,
            "is_active": b.is_active,
            "is_accepting_orders": b.is_accepting_orders,
            "max_capacity": capacity,
            "staff_count": staff_counts.get(b.pk, 0),
            "revenue": revenue,
            "cogs": cogs,
            "cogs_estimated": True,
            "salaries": total_salary,
            "monthly_salaries": monthly_salary,
            "net_profit": net_profit,
            "completed_orders": completed_orders_count,
            "active_orders": active_orders,
            "active_dine_in": active_dine_in,
            "load": load,
            "pct_load": pct_load,
            "avg_dispatch_score": avg_score,
            "dispatch_count": dispatch_count,
            "daily_revenue": branch_daily_revenue.get(bid, [0 for _ in range(days)]),
            "recent_dispatch": logs[:5],
        })

    branches.sort(key=lambda x: x["net_profit"], reverse=True)

    total_revenue = sum(b["revenue"] for b in branches)
    total_cogs = sum(b["cogs"] for b in branches)
    total_salaries = sum(b["salaries"] for b in branches)
    total_monthly_salaries = sum(b["monthly_salaries"] for b in branches)
    total_net_profit = total_revenue - total_cogs - total_salaries
    total_orders = sum(b["completed_orders"] for b in branches)

    return JsonResponse({
        "updated_at": timezone.localtime().strftime("%H:%M:%S"),
        "days": days,
        "summary": {
            "total_revenue": total_revenue,
            "total_cogs": total_cogs,
            "total_salaries": total_salaries,
            "total_monthly_salaries": total_monthly_salaries,
            "total_net_profit": total_net_profit,
            "total_orders": total_orders,
            "branch_count": len(branches),
        },
        "branches": branches,
        "employees": employee_rows,
        "note": (
            "Chi phí nguyên liệu (COGS) được ước tính từ đơn giá nguyên liệu × công thức món ăn "
            "(ProductIngredient). Lương chi nhánh được phân bổ theo kỳ báo cáo "
            "(lương tháng × số ngày / 30) và chỉ tính nhân viên đang hoạt động. "
            "Doanh thu chỉ gồm đơn đã hoàn thành và đã thanh toán (COD hoặc QR đã xác nhận)."
        ),
    })

@login_required
@require_http_methods(["GET", "POST", "PATCH", "DELETE"])
def api_admin_salaries(request):
    """Quản lý lương nhân viên: GET danh sách, POST/PATCH gán/sửa lương, DELETE xóa lương."""
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Permission denied"}, status=403)

    if request.method == "GET":
        employees = []
        for m in BranchMembership.objects.select_related(
            'branch', 'user', 'salary'
        ).all().order_by('id'):
            sal = _get_membership_salary(m)
            employees.append({
                "id": str(m.user.id),
                "full_name": m.user.get_full_name() or m.user.username,
                "username": m.user.username,
                "role": dict(User.ROLE_CHOICES).get(m.user.role, m.user.role),
                "branch": str(m.branch.id),
                "branch_name": _short_branch_name(m.branch.name),
                "is_active": m.user.is_active,
                "email": m.user.email or "—",
                "base_salary": float(sal.base_salary) if sal else 0,
                "allowance": float(sal.allowance) if sal else 0,
                "deduction": float(sal.deduction) if sal else 0,
                "net_salary": float(sal.net_salary) if sal else 0,
                "notes": sal.notes if sal else "",
                "updated_at": sal.updated_at.strftime("%d/%m/%Y %H:%M") if sal else "",
                "has_salary": sal is not None,
            })
        return JsonResponse({"employees": employees})

    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Dữ liệu gửi lên không hợp lệ."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Dữ liệu gửi lên phải có dạng đối tượng."}, status=400)

    user_id = _parse_id(payload.get("user_id"))
    if user_id is None:
        return JsonResponse({"error": "Thiếu hoặc sai user_id"}, status=400)

    user = User.objects.filter(pk=user_id).first()
    if user is None:
        return JsonResponse({"error": "Không tìm thấy người dùng"}, status=404)
    membership = BranchMembership.objects.select_related('branch').filter(user=user).first()
    if membership is None:
        return JsonResponse({"error": "Nhân viên chưa gán chi nhánh"}, status=400)

    if request.method == "DELETE":
        with transaction.atomic():
            sal = _get_membership_salary(membership)
            if sal is not None:
                sal.delete()
        return JsonResponse({"success": True, "message": "Đã xóa lương."})

    values = {}
    for field, label in (
        ("base_salary", "Lương cơ bản"),
        ("allowance", "Phụ cấp"),
        ("deduction", "Khấu trừ"),
    ):
        raw_value = payload.get(field, 0)
        if raw_value in (None, ""):
            raw_value = 0
        parsed = _parse_non_negative_int(raw_value)
        if parsed is None:
            return JsonResponse({"error": f"{label} không hợp lệ."}, status=400)
        values[field] = parsed

    if values["deduction"] > values["base_salary"] + values["allowance"]:
        return JsonResponse(
            {"error": "Khấu trừ không được lớn hơn tổng lương cơ bản và phụ cấp."},
            status=400,
        )

    notes, error = _clean_notes(payload.get("notes", ""), field="Ghi chú")
    if error:
        return error

    salary, created = EmployeeSalary.objects.update_or_create(
        branch_membership=membership,
        defaults={
            "base_salary": values["base_salary"],
            "allowance": values["allowance"],
            "deduction": values["deduction"],
            "notes": notes,
        },
    )
    return JsonResponse({
        "success": True,
        "created": created,
        "employee": {
            "id": str(user.id),
            "full_name": user.get_full_name() or user.username,
            "branch": str(membership.branch.id),
            "branch_name": _short_branch_name(membership.branch.name),
            "base_salary": float(salary.base_salary),
            "allowance": float(salary.allowance),
            "deduction": float(salary.deduction),
            "net_salary": float(salary.net_salary),
            "notes": salary.notes,
            "has_salary": True,
        },
    })
