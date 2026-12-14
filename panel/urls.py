from django.urls import path

from panel import views

app_name = 'panel'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    # users
    path('users/', views.users, name='users'),
    path('users/<int:user_id>/toggle/', views.toggle_user, name='toggle_user'),
    path('users/<int:user_id>/delete/', views.delete_user, name='delete_user'),
    path('users/<int:user_id>/role/', views.change_role, name='change_role'),
    path('users/<int:user_id>/suspend/', views.suspend_user, name='suspend_user'),
    path('users/<int:user_id>/unsuspend/', views.unsuspend_user, name='unsuspend_user'),
    path('users/<int:user_id>/verify/', views.verify_user, name='verify_user'),
    # products
    path('products/', views.products, name='products'),
    path('pending-products/', views.pending_products, name='pending_products'),
    path('products/<int:product_id>/approve/', views.approve_product, name='approve_product'),
    path('products/<int:product_id>/reject/', views.reject_product, name='reject_product'),
    path('products/<int:product_id>/toggle/', views.toggle_product, name='toggle_product'),
    path('products/<int:product_id>/delete/', views.delete_product, name='delete_product'),
    path('products/<int:product_id>/logs/', views.product_logs, name='product_logs'),
    path('activity/', views.activity_logs, name='activity_logs'),
    # transfers & payouts
    path('transfers/', views.transfers, name='transfers'),
    path('transfers/<int:transfer_id>/', views.transfer_detail, name='transfer_detail'),
    path('transfers/<int:transfer_id>/resolve/', views.resolve_transfer, name='resolve_transfer'),
    path('seller-payouts/', views.seller_payouts, name='seller_payouts'),
    path('seller-payouts/<int:transfer_id>/pay/', views.pay_seller, name='pay_seller'),
    path('payouts/', views.royalty_payouts, name='payouts'),
    path('payouts/<int:payout_id>/mark-paid/', views.mark_payout_paid, name='mark_payout_paid'),
    # analytics & reports
    path('analytics/', views.analytics, name='analytics'),
    path('reports/', views.reports, name='reports'),
    path('export/sales-csv/', views.export_sales_csv, name='export_sales_csv'),
    path('export/payouts-csv/', views.export_payouts_csv, name='export_payouts_csv'),
    path('export/users-csv/', views.export_users_csv, name='export_users_csv'),
    # categories
    path('categories/', views.categories, name='categories'),
    path('categories/create/', views.save_category, name='create_category'),
    path('categories/<int:category_id>/edit/', views.save_category, name='edit_category'),
    path('categories/<int:category_id>/toggle/', views.toggle_category, name='toggle_category'),
    path('categories/<int:category_id>/delete/', views.delete_category, name='delete_category'),
    # announcements
    path('announcements/', views.announcements, name='announcements'),
    path('announcements/create/', views.create_announcement, name='create_announcement'),
    path('announcements/<int:pk>/toggle/', views.toggle_announcement, name='toggle_announcement'),
    path('announcements/<int:pk>/delete/', views.delete_announcement, name='delete_announcement'),
    # settings
    path('settings/', views.settings_view, name='settings'),
    # blockchain
    path('blockchain/', views.blockchain, name='blockchain'),
    path('blockchain/settings/', views.blockchain_settings, name='blockchain_settings'),
    path('blockchain/deploy/', views.blockchain_deploy, name='blockchain_deploy'),
    path('blockchain/wallets/', views.blockchain_wallets, name='blockchain_wallets'),
    path('blockchain/sync/', views.blockchain_sync, name='blockchain_sync'),
    path('blockchain/sync/<int:product_id>/', views.blockchain_sync_product, name='blockchain_sync_product'),
    path('blockchain/verify/', views.blockchain_verify, name='blockchain_verify'),
    path('blockchain/explorer/', views.blockchain_explorer, name='blockchain_explorer'),
]
