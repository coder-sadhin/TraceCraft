from django.urls import path

from communication import views

notification_patterns = (
    [
        path('', views.notification_list, name='list'),
        path('<int:pk>/read/', views.notification_read, name='read'),
        path('mark-all-read/', views.notification_read_all, name='read_all'),
        path('unread-count/', views.unread_count, name='unread_count'),
    ],
    'notifications',
)

message_patterns = (
    [
        path('', views.inbox, name='inbox'),
        path('sent/', views.sent, name='sent'),
        path('compose/', views.compose, name='compose'),
        path('<int:pk>/', views.view_message, name='view'),
        path('<int:pk>/reply/', views.reply, name='reply'),
        path('<int:pk>/delete/', views.delete_message, name='delete'),
    ],
    'messages',
)
