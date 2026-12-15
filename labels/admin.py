from django.contrib import admin

from labels.models import ApiClient, LabelDesign, ScanRecord, SecurityLabel


@admin.register(SecurityLabel)
class SecurityLabelAdmin(admin.ModelAdmin):
    list_display = ('code', 'product', 'status', 'scan_count', 'anchor_network', 'created_at')
    list_filter = ('status', 'anchor_network')
    search_fields = ('code', 'product__unique_code', 'product__name')
    raw_id_fields = ('product',)


@admin.register(ScanRecord)
class ScanRecordAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'result', 'decoder_status', 'cell_integrity', 'decoded_code', 'label', 'source',
                    'ip_address')  # fmt: skip
    list_filter = ('result', 'decoder_status', 'source')


@admin.register(ApiClient)
class ApiClientAdmin(admin.ModelAdmin):
    list_display = ('name', 'key_id', 'is_active', 'rate_limit_per_minute', 'request_count', 'last_used_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'key_id')
    readonly_fields = ('key_id', 'secret', 'request_count', 'last_used_at', 'created_at')


admin.site.register(LabelDesign)
