from django.urls import path

from marketplace.views import main, orders, products, royalties, users

main_patterns = (
    [
        path('', main.index, name='index'),
        path('trace/<str:product_code>/', main.trace, name='trace'),
        path('authenticity/', main.authenticity, name='authenticity'),
        path('potters/', main.potters, name='potters'),
        path('features/', main.features, name='features'),
        path('process/', main.process, name='process'),
        path('technology/', main.technology, name='technology'),
        path('faq/', main.faq, name='faq'),
        path('verify-center/', main.verify_center, name='verify_center'),
        path('sample-label.png', main.sample_label, name='sample_label'),
    ],
    'main',
)

product_patterns = (
    [
        path('browse/', products.browse, name='browse'),
        path('list/', products.list_product, name='list'),
        path('my-products/', products.my_products, name='my_products'),
        path('wishlist/', products.wishlist, name='wishlist'),
        path('<str:product_code>/', products.product_detail, name='detail'),
        path('<str:product_code>/edit/', products.edit_product, name='edit'),
        path('<str:product_code>/resell/', products.resell_product, name='resell'),
        path('<str:product_code>/unlist/', products.unlist_product, name='unlist'),
        path('<str:product_code>/delete/', products.delete_product, name='delete'),
        path('<str:product_code>/reviews/', products.product_reviews, name='reviews'),
        path('<str:product_code>/review/', products.submit_review, name='submit_review'),
        path('<str:product_code>/favorite/', products.toggle_favorite, name='toggle_favorite'),
    ],
    'products',
)

order_patterns = (
    [
        path('checkout/<str:product_code>/', orders.checkout, name='checkout'),
        path('checkout/<str:product_code>/confirm/', orders.confirm_checkout, name='confirm_checkout'),
        path('upload-receipt/<int:transfer_id>/', orders.upload_receipt, name='upload_receipt'),
        path('verify-receipt/<int:transfer_id>/', orders.verify_receipt, name='verify_receipt'),
        path('update-shipping/<int:transfer_id>/', orders.update_shipping, name='update_shipping'),
        path('cancel/<int:transfer_id>/', orders.cancel_order, name='cancel'),
        path('my-orders/', orders.my_orders, name='my_orders'),
        path('order/<int:transfer_id>/', orders.order_detail, name='order_detail'),
        path('my-sales/', orders.my_sales, name='my_sales'),
        path('sale/<int:transfer_id>/', orders.sale_detail, name='sale_detail'),
        path('download/<str:token>/', orders.download, name='download'),
    ],
    'orders',
)

royalty_patterns = (
    [
        path('', royalties.dashboard, name='dashboard'),
    ],
    'royalties',
)

user_patterns = (
    [
        path('<str:username>/', users.public_profile, name='public_profile'),
    ],
    'users',
)
