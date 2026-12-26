"""
Điều phối đơn hàng tự động — chọn chi nhánh tốt nhất trong bán kính 10 km.

Công thức: Score = 0.50*D + 0.25*L + 0.15*R + 0.10*A (thang 0-100 mỗi thành phần)

- D: Khoảng cách (Haversine) — phi tuyến (^1.5), phạt mạnh khoảng cách xa
- L: Tải công việc — 100 khi rảnh, 0 khi đầy
- R: Đánh giá — Bayesian average để tránh nhiễu mẫu nhỏ
- A: Sẵn sàng — 100 nếu is_accepting_orders=True (đã lọc cứng trước)

QUY TẮC VANG (hard filters) — chi nhánh nào vi phạm một quy tắc nào sẽ bị loại hoàn toàn,
không bao giờ được chọn:

1. is_active=True (chi nhánh đang hoạt động)
2. is_accepting_orders=True (chi nhánh đang mở cửa, nhận đơn) — chi nhánh đã đóng cửa sẽ bị loại hoàn toàn
3. Không quá tải: load < max_capacity và max_capacity > 0
4. Trong bán kính 10 km từ điểm giao hàng
5. Có tọa độ (latitude, longitude) hợp lệ
6. Đủ nguyên liệu để chế biến các món trong đơn
7. Tất cả các món trong đơn phải có BranchProductAvailability.status != 'off' tại chi nhánh đó
   (món đã tắt/bật tắt sẽ loại chi nhánh)

Nếu KHÔNG có chi nhánh nào đủ toàn bộ quy tắc → trả về (None, 'no_candidate', breakdown).
Đơn vẫn được tạo thành công nhưng branch=null, để chi nhánh khác sau đó chủ động nhận.
"""

import math
from decimal import Decimal

from django.db.models import Count

from branches.models import Branch, Ingredient
from orders.models import Order, Product, ProductIngredient, BranchProductAvailability


WEIGHTS = {"D": 0.50, "L": 0.25, "R": 0.15, "A": 0.10}
MAX_DISTANCE_KM = 10.0
DISTANCE_EXPONENT = 1.5  # phạt mạnh khoảng cách xa
MAX_INGREDIENT_QUANTITY = Decimal("99999999.99")

PRIOR_RATING = 3.5
PRIOR_COUNT = 5

ACTIVE_STATUSES = [
    Order.Status.PENDING,
    Order.Status.CONFIRMED,
    Order.Status.PREPARING,
    Order.Status.READY,
    Order.Status.DELIVERING,
]

VN_LAT_RANGE = (8.0, 24.0)
VN_LNG_RANGE = (102.0, 110.0)


def haversine_km(lat1, lng1, lat2, lng2):
    """Khoảng cách đường chim bay (km) giữa hai tọa độ."""
    R = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def is_valid_vn_coords(lat, lng):
    return (VN_LAT_RANGE[0] <= lat <= VN_LAT_RANGE[1]
            and VN_LNG_RANGE[0] <= lng <= VN_LNG_RANGE[1])


def _distance_score(dist_km):
    """Điểm khoảng cách 0-100, phi tuyến ^1.5 — phạt mạnh khoảng cách xa."""
    if dist_km >= MAX_DISTANCE_KM:
        return 0.0
    ratio = 1.0 - dist_km / MAX_DISTANCE_KM
    return 100.0 * (ratio ** DISTANCE_EXPONENT)


def _active_load(branch):
    return Order.objects.filter(branch=branch, status__in=ACTIVE_STATUSES).count()


def _rating_score(branch):
    """Bayesian average — tránh 1 đánh giá 5★ ăn điểm hơn 100 đánh giá 4.8★."""
    r = float(branch.rating or 0)
    n = branch.rating_count or 0
    adjusted = (r * n + PRIOR_RATING * PRIOR_COUNT) / (n + PRIOR_COUNT)
    return 20 * adjusted


def _format_decimal_quantity(value):
    text = format(Decimal(str(value)).normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _branch_ingredient_map(branch, for_update=False):
    queryset = Ingredient.objects.filter(branch=branch).order_by("pk")
    if for_update:
        queryset = queryset.select_for_update()
    return {ing.name.lower(): ing for ing in queryset}


def ingredient_needs_from_quantities(product_quantities):
    """Tính tổng nguyên liệu cần cho {product_id: số lượng phần}."""
    product_quantities = {
        product_id: quantity
        for product_id, quantity in product_quantities.items()
        if product_id and quantity
    }
    if not product_quantities:
        return {}
    needs = {}
    recipes = ProductIngredient.objects.filter(product_id__in=list(product_quantities.keys()))
    for recipe in recipes:
        product_quantity = product_quantities.get(recipe.product_id)
        if not product_quantity:
            continue
        qty = Decimal(str(recipe.quantity_per_portion)) * Decimal(str(product_quantity))
        if qty <= 0:
            continue
        key = recipe.ingredient_name.lower()
        need = needs.get(key)
        if need is None:
            need = {
                "name": recipe.ingredient_name,
                "quantity": Decimal("0"),
                "unit": recipe.unit or "",
            }
            needs[key] = need
        need["quantity"] += qty
        if not need.get("unit") and recipe.unit:
            need["unit"] = recipe.unit
    return needs


def ingredient_needs_for_items(items):
    product_quantities = {}
    for item in items:
        if item.product_id:
            product_quantities[item.product_id] = (
                product_quantities.get(item.product_id, 0) + item.quantity
            )
    return ingredient_needs_from_quantities(product_quantities)


def ingredient_shortage_for_needs(branch, needs, for_update=False):
    """Trả danh sách nguyên liệu thiếu (không rỗng nếu không đủ)."""
    if not needs:
        return []
    stock = _branch_ingredient_map(branch, for_update=for_update)
    shortages = []
    for key, need in needs.items():
        ingredient = stock.get(key)
        available = Decimal(str(ingredient.quantity)) if ingredient is not None else Decimal("0")
        required = need["quantity"]
        if available < required:
            shortages.append({
                "name": ingredient.name if ingredient is not None else need["name"],
                "required": required,
                "available": available,
                "unit": ingredient.unit if ingredient is not None else need.get("unit", ""),
            })
    return shortages


def ingredient_shortage(branch, items, for_update=False):
    return ingredient_shortage_for_needs(
        branch, ingredient_needs_for_items(items), for_update=for_update,
    )


def format_ingredient_shortage(shortages):
    parts = []
    for shortage in shortages:
        unit = f" {shortage['unit']}" if shortage.get("unit") else ""
        parts.append(
            f"{shortage['name']} (cần {_format_decimal_quantity(shortage['required'])}{unit}, "
            f"còn {_format_decimal_quantity(shortage['available'])}{unit})"
        )
    return ", ".join(parts)


def deduct_ingredients_for_needs(branch, needs):
    """Trừ kho theo đúng định lượng; trả [] nếu thành công, hoặc danh sách thiếu (không trừ gì)."""
    if not needs:
        return []
    stock = _branch_ingredient_map(branch, for_update=True)
    shortages = []
    for key, need in needs.items():
        ingredient = stock.get(key)
        available = Decimal(str(ingredient.quantity)) if ingredient is not None else Decimal("0")
        if available < need["quantity"]:
            shortages.append({
                "name": ingredient.name if ingredient is not None else need["name"],
                "required": need["quantity"],
                "available": available,
                "unit": ingredient.unit if ingredient is not None else need.get("unit", ""),
            })
    if shortages:
        return shortages
    for key, need in needs.items():
        ingredient = stock[key]
        ingredient.quantity = Decimal(str(ingredient.quantity)) - need["quantity"]
        ingredient.save(update_fields=("quantity", "updated_at"))
    return []


def deduct_ingredients_for_items(branch, items):
    return deduct_ingredients_for_needs(branch, ingredient_needs_for_items(items))


def restock_ingredients_for_needs(branch, needs):
    if not needs:
        return
    stock = _branch_ingredient_map(branch, for_update=True)
    for key, need in needs.items():
        ingredient = stock.get(key)
        if ingredient is None:
            continue
        restored = Decimal(str(ingredient.quantity)) + need["quantity"]
        ingredient.quantity = min(MAX_INGREDIENT_QUANTITY, restored)
        ingredient.save(update_fields=("quantity", "updated_at"))


def restock_ingredients_for_items(branch, items):
    restock_ingredients_for_needs(branch, ingredient_needs_for_items(items))


def refresh_branch_product_availability(branch):
    """Đồng bộ trạng thái món active có công thức tại chi nhánh theo tồn kho hiện tại.

    - off: thiếu nguyên liệu để làm 1 phần
    - low: đủ 1 phần nhưng sau khi làm 1 phần còn <= min_quantity
    - on: còn lại
    Món không có công thức được giữ nguyên (không tạo/không đổi trạng thái).
    """
    products = list(
        Product.objects.filter(is_active=True, recipe_items__isnull=False).distinct()
    )
    if not products:
        return {}
    product_ids = [product.pk for product in products]
    recipes_by_product = {}
    for recipe in ProductIngredient.objects.filter(product_id__in=product_ids):
        recipes_by_product.setdefault(recipe.product_id, []).append(recipe)

    stock = {}
    minimums = {}
    for name, quantity, min_quantity in Ingredient.objects.filter(branch=branch).values_list(
        "name", "quantity", "min_quantity"
    ):
        key = name.lower()
        stock[key] = Decimal(str(quantity))
        minimums[key] = Decimal(str(min_quantity))

    existing = {
        av.product_id: av
        for av in BranchProductAvailability.objects.filter(branch=branch, product_id__in=product_ids)
    }
    result = {}
    for product in products:
        can_make = True
        low = False
        for recipe in recipes_by_product.get(product.pk, []):
            key = recipe.ingredient_name.lower()
            available = stock.get(key)
            need = Decimal(str(recipe.quantity_per_portion))
            if available is None or available < need:
                can_make = False
                break
            if available - need <= minimums.get(key, Decimal("0")):
                low = True
        if not can_make:
            status = BranchProductAvailability.Status.OUT_OF_STOCK
        elif low:
            status = BranchProductAvailability.Status.LOW
        else:
            status = BranchProductAvailability.Status.AVAILABLE
        availability = existing.get(product.pk)
        if availability is None:
            BranchProductAvailability.objects.create(
                branch=branch, product=product, status=status,
            )
        elif availability.status != status:
            availability.status = status
            availability.save(update_fields=("status", "updated_at"))
        result[product.pk] = status
    return result


def product_branch_availability(products):
    """Tính trạng thái món tại từng chi nhánh active cho danh sách sản phẩm.

    Trả (tổng số chi nhánh active, {product_id: {branch_id: 'on'|'low'|'off'}}).
    Một chi nhánh được coi là phục vụ được món khi: đang active, đang nhận đơn,
    chưa vượt công suất, món không bị tắt và đủ nguyên liệu cho 1 phần.
    """
    products = list(products)
    product_ids = [product.pk for product in products]
    branches = list(Branch.objects.filter(is_active=True).order_by("pk"))
    total = len(branches)
    availability = {product_id: {} for product_id in product_ids}
    if not branches or not product_ids:
        return total, availability

    branch_ids = [branch.pk for branch in branches]
    rows = {}
    for av in BranchProductAvailability.objects.filter(
        branch_id__in=branch_ids, product_id__in=product_ids,
    ):
        rows[(av.product_id, av.branch_id)] = av.status

    recipes_by_product = {}
    for recipe in ProductIngredient.objects.filter(product_id__in=product_ids):
        recipes_by_product.setdefault(recipe.product_id, []).append(recipe)

    loads = dict(
        Order.objects.filter(branch_id__in=branch_ids, status__in=ACTIVE_STATUSES)
        .values("branch_id")
        .annotate(total=Count("id"))
        .values_list("branch_id", "total")
    )
    stock_by_branch = {}
    for ingredient in Ingredient.objects.filter(branch_id__in=branch_ids):
        entry = stock_by_branch.setdefault(ingredient.branch_id, {})
        entry[ingredient.name.lower()] = (
            Decimal(str(ingredient.quantity)),
            Decimal(str(ingredient.min_quantity)),
        )

    for branch in branches:
        capacity = branch.max_capacity or 0
        branch_ok = branch.is_accepting_orders and capacity > 0 and loads.get(branch.pk, 0) < capacity
        stock = stock_by_branch.get(branch.pk, {})
        for product in products:
            row_status = rows.get((product.pk, branch.pk))
            if not branch_ok or row_status == BranchProductAvailability.Status.OUT_OF_STOCK:
                availability[product.pk][branch.pk] = BranchProductAvailability.Status.OUT_OF_STOCK
                continue
            enough = True
            low = row_status == BranchProductAvailability.Status.LOW
            for recipe in recipes_by_product.get(product.pk, []):
                entry = stock.get(recipe.ingredient_name.lower())
                need = Decimal(str(recipe.quantity_per_portion))
                if entry is None or entry[0] < need:
                    enough = False
                    break
                if entry[0] - need <= entry[1]:
                    low = True
            if not enough:
                availability[product.pk][branch.pk] = BranchProductAvailability.Status.OUT_OF_STOCK
            elif low:
                availability[product.pk][branch.pk] = BranchProductAvailability.Status.LOW
            else:
                availability[product.pk][branch.pk] = BranchProductAvailability.Status.AVAILABLE
    return total, availability


def product_serviceable_somewhere(product):
    """Món còn có thể phục vụ ở ít nhất 1 chi nhánh active (không tắt món, đủ nguyên liệu).

    Bỏ qua trạng thái tạm ngưng/quá tải để đơn vẫn có thể xếp hàng chờ chi nhánh mở nhận.
    Nếu chưa có chi nhánh active nào thì coi như chưa có dữ liệu chặn (cho qua).
    """
    branches = list(Branch.objects.filter(is_active=True).order_by("pk"))
    if not branches:
        return True
    rows = dict(
        BranchProductAvailability.objects.filter(
            product=product, branch__in=branches,
        ).values_list("branch_id", "status")
    )
    recipes = list(ProductIngredient.objects.filter(product=product))
    for branch in branches:
        if rows.get(branch.pk) == BranchProductAvailability.Status.OUT_OF_STOCK:
            continue
        if not recipes:
            return True
        stock = {
            name.lower(): Decimal(str(quantity))
            for name, quantity in Ingredient.objects.filter(branch=branch).values_list("name", "quantity")
        }
        enough = True
        for recipe in recipes:
            available = stock.get(recipe.ingredient_name.lower())
            if available is None or available < Decimal(str(recipe.quantity_per_portion)):
                enough = False
                break
        if enough:
            return True
    return False


def branch_order_eligibility(branch, order):
    """Kiểm tra chi nhánh có đủ điều kiện nhận đơn hay không.

    Trả (True, '') hoặc (False, thông điệp lý do bằng tiếng Việt).
    Bán kính chỉ được kiểm tra khi cả đơn hàng và chi nhánh đều có tọa độ hợp lệ.
    """
    if not branch.is_active:
        return False, "Chi nhánh hiện không hoạt động."
    if not branch.is_accepting_orders:
        return False, "Chi nhánh đang tạm ngưng nhận đơn."
    capacity = branch.max_capacity or 0
    load = _active_load(branch)
    if order.pk and order.branch_id == branch.pk and order.status in ACTIVE_STATUSES:
        # Đơn đang được gán cho chính chi nhánh này đã nằm trong tải; không tính lặp.
        load = max(0, load - 1)
    if capacity <= 0 or load >= capacity:
        return False, "Chi nhánh đã đủ tải, không thể nhận thêm đơn."
    if (
        order.delivery_lat is not None
        and order.delivery_lng is not None
        and branch.latitude is not None
        and branch.longitude is not None
    ):
        try:
            order_lat = float(order.delivery_lat)
            order_lng = float(order.delivery_lng)
            branch_lat = float(branch.latitude)
            branch_lng = float(branch.longitude)
            coords_valid = (
                is_valid_vn_coords(order_lat, order_lng)
                and is_valid_vn_coords(branch_lat, branch_lng)
            )
        except (TypeError, ValueError):
            coords_valid = False
        if coords_valid:
            distance = haversine_km(order_lat, order_lng, branch_lat, branch_lng)
            if distance > MAX_DISTANCE_KM:
                return False, f"Đơn hàng nằm ngoài bán kính phục vụ {MAX_DISTANCE_KM}km của chi nhánh."
    if not _has_enough_ingredients(branch, order):
        shortages = ingredient_shortage(branch, order.items.all()) if order.pk else []
        detail = format_ingredient_shortage(shortages)
        if detail:
            return False, f"Chi nhánh không đủ nguyên liệu để chế biến đơn hàng: {detail}."
        return False, "Chi nhánh không đủ nguyên liệu để chế biến đơn hàng."
    if not _products_available(branch, order):
        return False, "Một số món trong đơn đang tạm hết tại chi nhánh."
    return True, ""


def _has_enough_ingredients(branch, order):
    """
    Kiểm tra xem chi nhánh có đủ nguyên liệu để làm tất cả các món trong đơn hàng hay không.
    Trả về True nếu đủ, False nếu thiếu bất kỳ nguyên liệu nào.
    """
    # Nếu order chưa được lưu vào DB (chưa có pk), ta không thể truy vấn items → bỏ qua kiểm tra
    if not order.pk:
        return True
    return not ingredient_shortage(branch, order.items.all())


def _products_available(branch, order):
    """
    Kiểm tra tất cả món trong đơn phải có BranchProductAvailability.status != 'off'
    tại chi nhánh đó. Nếu có bất kỳ món nào bị tắt hoàn toàn ('off') → trả về False.
    """
    if not order.pk:
        return True

    product_codes = set()
    for item in order.items.all():
        if item.product_id:
            product_codes.add(item.product_id)

    if not product_codes:
        return True

    # Lấy trạng thái availability của các món tại chi nhánh này
    availability_map = {
        av.product_id: av.status
        for av in BranchProductAvailability.objects.filter(
            branch=branch, product_id__in=product_codes
        )
    }

    # Nếu một món không có bản ghi availability nào → coi như có sẵn (mặc định on)
    # Chỉ loại chi nhánh khi có bản ghi và status == 'off'
    for product_code in product_codes:
        status = availability_map.get(product_code)
        if status == BranchProductAvailability.Status.OUT_OF_STOCK:
            return False

    return True


def select_best_branch(order, debug=False, lock_branches=False):
    """
    Trả về tuple (branch_or_none, reason, breakdown_dict).

    Chỉ trả về chi nhánh nếu nó TOÀN BỘ các quy tắc vàng. Nếu không có chi nhánh nào hợp lệ,
    trả về (None, 'no_candidate', breakdown) — đơn sẽ không bị gán nhầm vào chi nhánh đã đóng
    cửa, quá tải, ngoài bán kính, thiếu nguyên liệu, thiếu tọa độ hoặc có món bị tắt.
    """
    if order.delivery_lat is None or order.delivery_lng is None:
        return None, "missing_coordinates", {}

    lat = float(order.delivery_lat)
    lng = float(order.delivery_lng)
    if not is_valid_vn_coords(lat, lng):
        return None, "invalid_coordinates", {}

    candidates = Branch.objects.filter(is_active=True).order_by("pk")
    if lock_branches:
        candidates = candidates.select_for_update()

    scored = []
    for branch in candidates:
        # ---- Quy tắc 5: chi nhánh phải có tọa độ hợp lệ -----------------------
        if branch.latitude is None or branch.longitude is None:
            scored.append({
                "branch": branch,
                "score": 0,
                "D": 0, "L": 0, "R": 0, "A": 0,
                "distance_km": None,
                "load": 0,
                "max_capacity": branch.max_capacity or 0,
                "is_valid": False,
                "reason": "Thiếu tọa độ chi nhánh",
                "pct_load": 0,
            })
            continue

        # ---- Quy tắc 1-4, 6-7: hard filters ----------------------------------
        has_ingredients = _has_enough_ingredients(branch, order)
        products_available = _products_available(branch, order)

        load = _active_load(branch)
        capacity = branch.max_capacity or 0
        is_overloaded = (capacity <= 0 or load >= capacity)

        dist = haversine_km(lat, lng, float(branch.latitude), float(branch.longitude))
        is_too_far = dist > MAX_DISTANCE_KM

        is_accepting = branch.is_accepting_orders

        # Chi nhánh hợp lệ chỉ khi ĐẦY ĐỦ mọi điều kiện
        is_valid = (
            has_ingredients
            and products_available
            and not is_overloaded
            and not is_too_far
            and is_accepting
        )

        # Lý do từ chối (chỉ gán cho chi nhánh không hợp lệ, để hiển thị rõ ràng)
        reason = None
        if not is_accepting:
            reason = "Tạm ngưng nhận đơn"
        elif is_too_far:
            reason = f"Ngoài bán kính {MAX_DISTANCE_KM}km"
        elif not has_ingredients:
            reason = "Thiếu nguyên liệu"
        elif not products_available:
            reason = "Có món bị tắt"
        elif is_overloaded:
            reason = "Quá tải"

        # Tính điểm thành phần (chỉ có ý nghĩa khi is_valid=True)
        D = _distance_score(dist)
        L = 100.0 * (1 - load / capacity) if capacity > 0 else 0
        R = _rating_score(branch)
        A = 100.0 if is_accepting else 0

        score = (
            WEIGHTS["D"] * D + WEIGHTS["L"] * L + WEIGHTS["R"] * R + WEIGHTS["A"] * A
        ) if is_valid else 0

        scored.append({
            "branch": branch,
            "score": score,
            "D": D, "L": L, "R": R, "A": A,
            "distance_km": round(dist, 3),
            "load": load,
            "max_capacity": capacity,
            "is_valid": is_valid,
            "reason": reason,
            "pct_load": round(load / capacity * 100) if capacity > 0 else 0,
        })

    # Sắp xếp: hợp lệ lên trước → điểm cao hơn → gần hơn
    scored.sort(key=lambda x: (
        not x["is_valid"],
        -x["score"],
        x["distance_km"] if x["distance_km"] is not None else float("inf"),
    ))

    valid_branches = [c for c in scored if c["is_valid"]]
    best = valid_branches[0] if valid_branches else None

    breakdown = {
        "chosen_branch_id": best["branch"].pk if best else None,
        "score": round(best["score"], 2) if best else 0,
        "distance_km": best["distance_km"] if best else 0,
        "candidates": [
            {
                "branch_id": c["branch"].pk,
                "branch_name": c["branch"].name,
                "address": c["branch"].address,
                "score": round(c["score"], 2),
                "distance_km": c["distance_km"],
                "is_valid": c["is_valid"],
                "reason": c["reason"],
                "pct_load": c["pct_load"],
            }
            for c in scored
        ],
    }

    return (best["branch"] if best else None), ("ok" if best else "no_candidate"), breakdown
