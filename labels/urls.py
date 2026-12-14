from django.urls import path

from labels import views

app_name = 'labels'

urlpatterns = [
    path('verify/', views.verify, name='verify'),
    path('verify/result/<uuid:scan_id>/', views.verify_result, name='verify_result'),
    path('labels/', views.studio, name='studio'),
    path('labels/issue/<str:product_code>/', views.issue, name='issue'),
    path('labels/<int:pk>/', views.detail, name='detail'),
    path('labels/<int:pk>/png/', views.download_png, name='download_png'),
    path('labels/<int:pk>/sheet.pdf', views.download_sheet, name='download_sheet'),
    path('labels/<int:pk>/revoke/', views.revoke, name='revoke'),
    path('labels/<int:pk>/anchor/', views.anchor, name='anchor'),
    path('admin/labels/', views.admin_labels, name='admin_labels'),
    path('admin/labels/lab/', views.lab, name='lab'),
    path('admin/labels/lab/<str:kind>.png', views.lab_image, name='lab_image'),
    path('api/labels/decode/', views.api_decode, name='api_decode'),
    path('api/labels/verify/', views.api_verify, name='api_verify'),
]
