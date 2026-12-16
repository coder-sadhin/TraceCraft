from django.urls import path

from labels import admin_views, api_views, image_views, private_media, views

app_name = 'labels'

urlpatterns = [
    # public verification
    path('verify/', views.verify, name='verify'),
    path('verify/result/<uuid:scan_id>/', views.verify_result, name='verify_result'),
    path('verify/result/<uuid:scan_id>/photo.jpg', private_media.scan_photo, name='scan_photo'),
    path('verify/result/<uuid:scan_id>/damage.png', private_media.scan_damage, name='scan_damage'),
    path('verify/image/', image_views.verify_image, name='verify_image'),
    path('verify/image/result/<uuid:check_id>/', image_views.image_result, name='image_result'),
    path(
        'products/<str:product_code>/photos/<int:image_id>/download/',
        image_views.download_image,
        name='download_image',
    ),
    path('products/<str:product_code>/photos/download-all/', image_views.download_all, name='download_all_images'),
    path('labels/my-photos/', image_views.my_photos, name='my_photos'),
    path('labels/my-photos/<str:code>/download/', image_views.my_photo_download, name='my_photo_download'),
    # label studio (sellers)
    path('labels/', views.studio, name='studio'),
    path('labels/batch.pdf', views.download_batch, name='download_batch'),
    path('labels/issue/<str:product_code>/', views.issue, name='issue'),
    path('labels/<int:pk>/', views.detail, name='detail'),
    path('labels/<int:pk>/png/', views.download_png, name='download_png'),
    path('labels/<int:pk>/image.png', private_media.label_image, name='label_image'),
    path('certificates/<str:code>/image/', private_media.certificate_image, name='certificate_image'),
    path('orders/receipt/<int:transfer_id>/', private_media.receipt, name='receipt'),
    path('products/<str:product_code>/photos/<int:image_id>/image/', private_media.product_display_image,
         name='product_display_image'),  # fmt: skip
    path('products/<str:product_code>/photos/<int:image_id>/original/', private_media.product_original_image,
         name='product_original_image'),  # fmt: skip
    path('labels/<int:pk>/sheet.pdf', views.download_sheet, name='download_sheet'),
    path('labels/<int:pk>/print-test.pdf', views.print_test, name='print_test'),
    path('labels/<int:pk>/revoke/', views.revoke, name='revoke'),
    path('labels/<int:pk>/anchor/', views.anchor, name='anchor'),
    path('labels/design/<int:pk>/original.png', views.design_original, name='design_original'),
    # admin tools
    path('admin/labels/', admin_views.admin_labels, name='admin_labels'),
    path('admin/labels/designs/', admin_views.designs, name='designs'),
    path('admin/labels/designs/<int:pk>/', admin_views.design_detail, name='design_detail'),
    path('admin/labels/designs/<int:pk>/sample.png', admin_views.design_sample, name='design_sample'),
    path('admin/labels/designs/<int:pk>/action/', admin_views.design_action, name='design_action'),
    path('admin/labels/calibration/', admin_views.calibration, name='calibration'),
    path('admin/labels/calibration/sheet.pdf', admin_views.calibration_sheet, name='calibration_sheet'),
    path('admin/labels/calibration/apply/', admin_views.calibration_apply, name='calibration_apply'),
    path('admin/labels/lab/', admin_views.lab, name='lab'),
    path('admin/labels/lab/<str:kind>.png', admin_views.lab_image, name='lab_image'),
    path('admin/labels/images/', image_views.admin_images, name='admin_images'),
    path('admin/labels/evaluation/', admin_views.evaluation_page, name='evaluation'),
    path('admin/labels/evaluation/start/', admin_views.evaluation_start, name='evaluation_start'),
    path('admin/labels/evaluation/<int:pk>/status/', admin_views.evaluation_status, name='evaluation_status'),
    path('admin/labels/evaluation/<int:pk>/results.csv', admin_views.evaluation_csv, name='evaluation_csv'),
    # JSON API
    path('api/labels/decode/', views.api_decode, name='api_decode'),
    path('api/labels/verify/', views.api_verify, name='api_verify'),
    path('api/images/verify/', image_views.api_verify_image, name='api_verify_image'),
    # signed third-party API v1
    path('api/v1/', api_views.api_v1_info, name='api_v1_info'),
    path('api/v1/decode/', api_views.api_v1_decode, name='api_v1_decode'),
    path('api/v1/verify/', api_views.api_v1_verify, name='api_v1_verify'),
    path('api/v1/receipts/verify/', api_views.api_v1_receipt_verify, name='api_v1_receipt_verify'),
]
