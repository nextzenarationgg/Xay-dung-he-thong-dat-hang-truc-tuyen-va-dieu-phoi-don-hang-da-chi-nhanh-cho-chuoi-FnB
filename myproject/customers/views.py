import json
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from orders.services.dispatch import is_valid_vn_coords
from orders.views import customer_api

from .models import CustomerAddress


def _address_payload(address):
    return {
        "id": address.id,
        "label": address.label,
        "address": address.address,
        "latitude": float(address.latitude),
        "longitude": float(address.longitude),
        "is_default": address.is_default,
    }


def _address_list(user):
    return [_address_payload(item) for item in CustomerAddress.objects.filter(user=user)]


def _json_body(request):
    try:
        data = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


@customer_api
@require_http_methods(["GET", "POST"])
def customer_addresses(request):
    if request.method == "GET":
        return JsonResponse({"addresses": _address_list(request.user)})

    data = _json_body(request)
    if data is None:
        return JsonResponse({"error": "Dữ liệu địa chỉ không hợp lệ."}, status=400)

    label = data.get("label", "")
    address_text = data.get("address", "")
    if not isinstance(label, str) or not isinstance(address_text, str):
        return JsonResponse({"error": "Tên gọi và địa chỉ phải là văn bản."}, status=400)
    label = label.strip()
    address_text = address_text.strip()
    if not label or len(label) > 80:
        return JsonResponse({"error": "Tên địa chỉ cần có từ 1 đến 80 ký tự."}, status=400)
    if not address_text or len(address_text) > 500:
        return JsonResponse({"error": "Địa chỉ cần có từ 1 đến 500 ký tự."}, status=400)

    try:
        latitude = Decimal(str(data.get("latitude")))
        longitude = Decimal(str(data.get("longitude")))
        valid_coords = is_valid_vn_coords(float(latitude), float(longitude))
    except (InvalidOperation, TypeError, ValueError, OverflowError):
        valid_coords = False
    if not valid_coords:
        return JsonResponse(
            {"error": "Vui lòng chọn vị trí hợp lệ tại Việt Nam trên bản đồ."},
            status=400,
        )

    with transaction.atomic():
        make_default = not CustomerAddress.objects.filter(user=request.user).exists()
        if make_default:
            CustomerAddress.objects.filter(user=request.user, is_default=True).update(is_default=False)
        created = CustomerAddress.objects.create(
            user=request.user,
            label=label,
            address=address_text,
            latitude=latitude,
            longitude=longitude,
            is_default=make_default,
        )
    return JsonResponse(
        {"address": _address_payload(created), "addresses": _address_list(request.user)},
        status=201,
    )


@customer_api
@require_http_methods(["PATCH", "DELETE"])
def customer_address_detail(request, address_id):
    address = get_object_or_404(CustomerAddress, id=address_id, user=request.user)

    if request.method == "PATCH":
        data = _json_body(request)
        if data is None or data.get("is_default") is not True:
            return JsonResponse(
                {"error": "Yêu cầu đặt địa chỉ này làm mặc định không hợp lệ."},
                status=400,
            )
        with transaction.atomic():
            CustomerAddress.objects.filter(user=request.user, is_default=True).update(is_default=False)
            address.is_default = True
            address.save(update_fields=["is_default"])
        return JsonResponse({"addresses": _address_list(request.user)})

    with transaction.atomic():
        was_default = address.is_default
        address.delete()
        if was_default:
            next_address = CustomerAddress.objects.filter(user=request.user).first()
            if next_address:
                next_address.is_default = True
                next_address.save(update_fields=["is_default"])
    return JsonResponse({"addresses": _address_list(request.user)})
