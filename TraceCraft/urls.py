from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from communication.urls import message_patterns, notification_patterns
from marketplace.urls import (
    main_patterns,
    order_patterns,
    product_patterns,
    royalty_patterns,
    user_patterns,
)

admin.site.site_header = f'{settings.SITE_NAME} database admin'

urlpatterns = [
    path('management/', admin.site.urls),  # Django (Jazzmin) admin
    path('', include('labels.urls')),  # security labels, /verify/, label API
    path('admin/', include('panel.urls')),  # marketplace admin panel
    path('auth/', include('customauth.urls')),
    path('dashboard/', include('dashboard.urls')),
    path('products/', include(product_patterns)),
    path('orders/', include(order_patterns)),
    path('royalties/', include(royalty_patterns)),
    path('users/', include(user_patterns)),
    path('notifications/', include(notification_patterns)),
    path('messages/', include(message_patterns)),
    path('', include(main_patterns)),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
