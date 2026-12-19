from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.shortcuts import render, redirect
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.contrib.auth import authenticate, login, logout
from django.views.decorators.http import require_http_methods
from django.db.models import Count, Q, Sum
from django.utils import timezone
from datetime import timedelta
import json

from accounts.models import BranchMembership, User
from branches.models import Branch
from orders.models import (
    Order,
    DispatchLog,
    PaymentTransaction,
    DineInOrder,
    DineInPaymentTransaction,
)

User = get_user_model()


@login_required
def branch_admin_dashboard(request):
    if request.user.role not in ['branch_admin', 'branch_staff']:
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
    })


@login_required
def system_admin_dashboard(request):
    if request.user.role != 'super_admin':
        raise PermissionDenied
    return render(request, 'super_admin/admin.html')


def login_view(request):
    error = ''
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None and user.is_active:
            if user.role in ['branch_admin', 'branch_staff', 'super_admin']:
                login(request, user)
                if user.role in ['branch_admin', 'branch_staff']:
                    return redirect('branch_admin_dashboard')
                return redirect('system_admin_dashboard')
            error = 'Tài khoản không có quyền quản trị.'
        else:
            error = 'Tên đăng nhập hoặc mật khẩu không đúng.'
    return render(request, 'dashboard/login.html', {'error': error})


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

    if request.method == "GET":
        data = []
        data.append({
            "id": "ALL", "name": "Hộp chung (Chờ điều phối)", "address": "Toàn hệ thống",
            "is_active": True, "is_accepting_orders": True, "max_capacity": 0,
            "active_orders": 0, "phone": "N/A", "staff_count": 0, "lat": 0, "lng": 0
        })
        
        branches = Branch.objects.all().order_by('id')
        for b in branches:
            active_orders = Order.objects.filter(
                branch=b, status__in=['pending', 'confirmed', 'preparing', 'ready', 'delivering']
            ).count()
            staff_count = BranchMembership.objects.filter(branch=b).count()
            name = b.name
            if name.startswith('Miêu Quán '):
                name = name[len('Miêu Quán '):]

            data.append({
                "id": str(b.id), "name": name, "address": b.address,
                "is_active": b.is_active, "is_accepting_orders": b.is_accepting_orders,
                "max_capacity": b.max_capacity, "active_orders": active_orders,
                "phone": b.phone or "Chưa có", "staff_count": staff_count,
                "lat": float(b.latitude) if b.latitude else 21.0285,
                "lng": float(b.longitude) if b.longitude else 105.8542
            })
        return JsonResponse({"branches": data})
        
    elif request.method == "PATCH":
        try:
            payload = json.loads(request.body)
            branch_id = payload.get("branch_id")
            if branch_id == "ALL":
                return JsonResponse({"error": "Không thể sửa hộp chung"}, status=400)
            branch = Branch.objects.get(id=branch_id)
            if "is_active" in payload:
                branch.is_active = payload["is_active"]
            if "is_accepting_orders" in payload:
                branch.is_accepting_orders = payload["is_accepting_orders"]
            branch.save()
            return JsonResponse({"success": True})
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)


@login_required
@require_http_methods(["GET", "PATCH"])
def api_admin_users(request):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Permission denied"}, status=403)

    if request.method == "GET":
        users = User.objects.all().order_by('id')
        data = []
        role_map = {
            'customer': 'Khách hàng', 'branch_staff': 'Nhân viên chi nhánh',
            'delivery': 'Giao hàng', 'branch_admin': 'Quản trị chi nhánh', 'super_admin': 'Quản trị tổng'
        }
        for u in users:
            branch_name = "—"
            if hasattr(u, 'branch_membership') and u.branch_membership:
                branch_name = u.branch_membership.branch.name
                if branch_name.startswith('Miêu Quán '):
                    branch_name = branch_name[len('Miêu Quán '):]
            data.append({
                "id": str(u.id), "full_name": u.get_full_name() or u.username,
                "role": role_map.get(u.role, u.role), "branch": branch_name,
                "email": u.email or "Chưa có email", "is_active": u.is_active,
                "date_joined": u.date_joined.strftime('%d.%m.%Y')
            })
        return JsonResponse({"users": data})

    elif request.method == "PATCH":
        try:
            payload = json.loads(request.body)
            user = User.objects.get(id=payload.get("user_id"))
            if "is_active" in payload:
                user.is_active = payload["is_active"]
            user.save()
            return JsonResponse({"success": True})
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)


@login_required
@require_http_methods(["GET"])
def api_admin_orders(request):
    if request.user.role != 'super_admin':
        return JsonResponse({"error": "Permission denied"}, status=403)
    
    status_map = {
        'pending': 0, 'confirmed': 1, 'preparing': 2, 'ready': 3,
        'delivering': 4, 'completed': 5, 'cancelled': -1
    }
    pay_map = {'cod': 'Tiền mặt', 'qr': 'Chuyển khoản', 'momo': 'Ví MoMo', 'card': 'Thẻ ngân hàng'}
    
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
                "ok": True, "score": float(log.score) if log.score else 0,
                "dist": float(log.distance_km) if log.distance_km else 0, "why": log.reason
            })
        if not snap and o.branch:
            snap.append({"id": str(o.branch.id), "ok": True, "score": 100, "dist": 2.0, "why": "Tự động"})

        audit = [{"t": o.created_at.strftime('%H:%M'), "who": "Khách hàng", "ev": "Đặt đơn " + o.code}]
        if o.accepted_at:
            audit.append({"t": o.accepted_at.strftime('%H:%M'), "who": "Chi nhánh", "ev": "Đã xác nhận đơn"})
        if o.status == 'completed':
            audit.append({"t": o.created_at.strftime('%H:%M'), "who": "Shipper", "ev": "Giao thành công"})

        data.append({
            "no": o.code, "cust": o.customer.get_full_name() or o.customer.username,
            "tel": o.recipient_phone, "br": str(o.branch.id) if o.branch else "ALL",
            "items": items_data, "st": st, "pay": pay_map.get(o.payment_method, o.payment_method),
            "ps": "Đã thanh toán" if o.payment_status == 'paid' else "Chờ thanh toán",
            "t": o.created_at.strftime('%H:%M'), "ago": ago,
            "lat": float(o.delivery_lat) if o.delivery_lat else 21.0285,
            "lng": float(o.delivery_lng) if o.delivery_lng else 105.8542,
            "address": o.delivery_address,
            "sub": o.subtotal, "fee": o.delivery_fee, "total": o.total,
            "note": o.note, "ship": o.shipper.username if o.shipper else None,
            "pt": [150, 272], "snap": snap, "audit": audit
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
    completed_today = today_orders.filter(status=Order.Status.COMPLETED)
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
    ).values("created_at", "total", "status")
    for order in period_orders:
        order_date = timezone.localtime(order["created_at"]).date().isoformat()
        if order_date not in series:
            continue
        series[order_date]["orders"] += 1
        if order["status"] == Order.Status.COMPLETED:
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
        staff_count=Count("members", distinct=True),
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

    try:
        days = int(request.GET.get("days", "7"))
    except (TypeError, ValueError):
        days = 7
    if days not in (7, 14):
        days = 7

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
    ).values("created_at", "total", "branch_id")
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
        payload = json.loads(request.body)
        order_code = payload.get("order_code")
        new_branch_id = payload.get("branch_id")
        
        if new_branch_id == "ALL":
            return JsonResponse({"error": "Không thể chuyển về Hộp chung"}, status=400)
            
        order = Order.objects.get(code=order_code)
        branch = Branch.objects.get(id=new_branch_id)
        order.branch = branch
        order.save()
        
        DispatchLog.objects.create(
            order=order, chosen_branch=branch, reason="manual",
            breakdown={"message": "Chuyển bếp thủ công bởi Quản trị"}
        )
        return JsonResponse({"success": True})
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)
