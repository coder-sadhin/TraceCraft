from django.contrib import admin

from marketplace.models import (
    Category,
    OwnershipTransfer,
    PlatformSettings,
    Product,
    ProductActivity,
    ProductImage,
    Review,
    RoyaltyPayment,
    Wishlist,
)


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        'unique_code',
        'name',
        'category',
        'creator',
        'current_owner',
        'current_price',
        'status',
        'is_listed',
        'is_approved',
        'created_at',
    )
    list_filter = ('status', 'is_listed', 'is_approved', 'category', 'clay_body', 'firing_technique')
    search_fields = ('unique_code', 'name', 'creator__email', 'creator__username')
    inlines = [ProductImageInline]
    raw_id_fields = ('creator', 'current_owner')


@admin.register(OwnershipTransfer)
class OwnershipTransferAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'product',
        'from_user',
        'to_user',
        'sale_price',
        'royalty_amount',
        'platform_fee',
        'status',
        'seller_paid',
        'created_at',
    )
    list_filter = ('status', 'seller_paid')
    search_fields = ('product__unique_code', 'product__name')
    raw_id_fields = ('product', 'from_user', 'to_user')


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'is_active')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(ProductActivity)
class ProductActivityAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'activity_type', 'user', 'product', 'ip_address')
    list_filter = ('activity_type',)
    readonly_fields = [f.name for f in ProductActivity._meta.fields]


admin.site.register([Review, Wishlist, RoyaltyPayment, PlatformSettings])
