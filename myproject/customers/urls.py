from django.urls import path
from orders.views import admin_product_create
from orders import views as order_views
from orders.views import (
    gogoduk_proxy_suggest, gogoduk_proxy_resolve, nominatim_proxy_reverse,
    branch_ingredient_list, branch_ingredient_detail, branch_order_history,
    branch_table_list, branch_table_detail, branch_dine_in_orders,
    update_dine_in_order_status, public_table_info, public_create_dine_in_order,
    branch_table_payment, branch_dine_in_payment_status,
    branch_product_update, branch_product_recipe_update,
    branch_inventory_save, branch_purchase_history,
    admin_product_create, admin_all_ingredients,
    branch_members_list, branch_member_add, branch_member_remove,
    branch_member_change_role, branch_members_stats,
    branch_finance_report,
    branch_payroll_list, branch_payroll_stats, branch_payroll_upsert,
    branch_payroll_change_status, branch_payroll_export_csv
)

from . import views_prototype
from . import views as customer_views

urlpatterns = [
    path("", views_prototype.home, name="customer_home"),
    path("customer/signin/", views_prototype.signin_signup, name="customer_signin_signup"),
    path("customer/logout/", views_prototype.logout_customer, name="customer_logout"),
    path("api/products/", order_views.product_list, name="product_list"),
    path("api/admin/products/", order_views.admin_product_list, name="admin_product_list"),
    path("api/cart/", order_views.cart_detail, name="cart_detail"),
    path("api/cart/items/<str:product_code>/", order_views.cart_item, name="cart_item"),
    path("api/orders/", order_views.order_list_create, name="order_list_create"),
    path("api/customer/reviews/", order_views.customer_reviews, name="customer_reviews"),
    path("api/products/<str:product_code>/reviews/", order_views.product_reviews, name="product_reviews"),
    path(
        "api/customer/addresses/",
        customer_views.customer_addresses,
        name="customer_addresses",
    ),
    path(
        "api/customer/addresses/<int:address_id>/",
        customer_views.customer_address_detail,
        name="customer_address_detail",
    ),
    path(
        "api/customer/nearby-branches/",
        customer_views.customer_nearby_branches,
        name="customer_nearby_branches",
    ),
    path("api/orders/<str:code>/", order_views.order_detail, name="order_detail"),
    path("api/orders/<str:code>/cancel/", order_views.cancel_order, name="cancel_order"),
    path('api/admin/products/create/', admin_product_create, name='admin_product_create'),
    path("api/branch/orders/", order_views.branch_order_list, name="branch_order_list"),
    path(
        "api/branch/accepting-orders/",
        order_views.update_branch_accepting_orders,
        name="update_branch_accepting_orders",
    ),
    path('api/admin/ingredients/', admin_all_ingredients, name='admin_all_ingredients'),
    path('qr-menu/<uuid:qr_code>/', views_prototype.qr_menu, name='qr_menu'),

    path("api/branch/product-availability/", order_views.branch_product_availability, name="branch_product_availability"),
    
    # API Địa chỉ
    path('api/gogoduk/suggest/', gogoduk_proxy_suggest, name='gogoduk_suggest'),
    path('api/gogoduk/resolve/', gogoduk_proxy_resolve, name='gogoduk_resolve'),
    path('api/nominatim/reverse/', nominatim_proxy_reverse, name='nominatim_reverse'),
    
    # API Nguyên vật liệu & Lịch sử
    path('api/branch/ingredients/', branch_ingredient_list, name='branch_ingredient_list'),
    path('api/branch/ingredients/<int:pk>/', branch_ingredient_detail, name='branch_ingredient_detail'),
    path('api/branch/order-history/', branch_order_history, name='branch_order_history'),
    
    # API Nhập kho & Lịch sử nhập kho
    path('api/branch/inventory/save/', branch_inventory_save, name='branch_inventory_save'),
    path('api/branch/purchase-history/', branch_purchase_history, name='branch_purchase_history'),
    
    # API Bàn & Đơn gọi món tại bàn (Dành cho Nhân viên)
    path('api/branch/tables/', branch_table_list, name='branch_table_list'),
    path('api/branch/tables/<int:pk>/', branch_table_detail, name='branch_table_detail'),
    path('api/branch/tables/<int:pk>/payment/', branch_table_payment, name='branch_table_payment'),
    path('api/branch/dine-in-payments/<str:invoice_number>/', branch_dine_in_payment_status, name='branch_dine_in_payment_status'),
    path('api/branch/dine-in-orders/', branch_dine_in_orders, name='branch_dine_in_orders'),
    path('api/branch/dine-in-orders/<int:pk>/status/', update_dine_in_order_status, name='update_dine_in_order_status'),
    
    # API Public cho Khách quét QR
    path('api/public/table/<uuid:qr_code>/', public_table_info, name='public_table_info'),
    path('api/public/dine-in-orders/', public_create_dine_in_order, name='public_create_dine_in_order'),

    # API Sửa thông tin món ăn & Định lượng nguyên liệu
    path('api/branch/products/<str:code>/update/', branch_product_update, name='branch_product_update'),
    path('api/branch/products/<str:code>/recipe/', branch_product_recipe_update, name='branch_product_recipe_update'),

    # API Cập nhật trạng thái đơn / Shipper tự nhận đơn
    path("api/branch/orders/<str:code>/claim/", order_views.claim_branch_order, name="claim_branch_order"),
    path("api/branch/orders/<str:code>/claim-delivery/", order_views.claim_delivery_order, name="claim_delivery_order"),
    path("api/branch/orders/<str:code>/status/", order_views.update_branch_order_status, name="update_branch_order_status"),
    path("api/branch/orders/<str:code>/cod-payment/", order_views.confirm_branch_cod_payment, name="confirm_branch_cod_payment"),

    # API Quản lý thành viên chi nhánh (chỉ branch_admin)
    path("api/branch/members/", order_views.branch_members_list, name="branch_members_list"),
    path("api/branch/members/add/", order_views.branch_member_add, name="branch_member_add"),
    path("api/branch/members/<int:user_id>/remove/", order_views.branch_member_remove, name="branch_member_remove"),
    path("api/branch/members/<int:user_id>/change-role/", order_views.branch_member_change_role, name="branch_member_change_role"),
    path("api/branch/members/stats/", order_views.branch_members_stats, name="branch_members_stats"),

    # API Báo cáo thu chi chi nhánh (branch_admin xem đủ; branch_staff ẩn lương/lợi nhuận)
    path("api/branch/finance-report/", order_views.branch_finance_report, name="branch_finance_report"),

    # API Lương tháng chi nhánh (chỉ branch_admin)
    path("api/branch/payroll/", order_views.branch_payroll_list, name="branch_payroll_list"),
    path("api/branch/payroll/stats/", order_views.branch_payroll_stats, name="branch_payroll_stats"),
    path("api/branch/payroll/upsert/", order_views.branch_payroll_upsert, name="branch_payroll_upsert"),
    path("api/branch/payroll/<int:payroll_id>/status/", order_views.branch_payroll_change_status, name="branch_payroll_change_status"),
    path("api/branch/payroll/export/", order_views.branch_payroll_export_csv, name="branch_payroll_export_csv"),

    path(
        "api/orders/<str:code>/payment/",
        order_views.start_sepay_payment,
        name="start_sepay_payment",
    ),
    path("payments/sepay/ipn/", order_views.sepay_ipn, name="sepay_ipn"),
    path(
        "payments/sepay/dine-in-return/<str:result>/<str:invoice_number>/",
        order_views.sepay_dine_in_payment_return,
        name="sepay_dine_in_payment_return",
    ),
    path(
        "payments/sepay/return/<str:result>/<str:invoice_number>/",
        order_views.sepay_payment_return,
        name="sepay_payment_return",
    ),
]
