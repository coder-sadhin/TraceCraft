from django.contrib import admin

from labels.models import LabelDesign, ScanRecord, SecurityLabel


@admin.register(SecurityLabel)
class SecurityLabelAdmin(admin.ModelAdmin):
    list_display = ('code', 'product', 'status', 'scan_count', 'anchor_network', 'created_at')
    list_filter = ('status', 'anchor_network')
    search_fields = ('code', 'product__unique_code', 'product__name')
    raw_id_fields = ('product',)


@admin.register(ScanRecord)
class ScanRecordAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'result', 'decoder_status', 'decoded_code', 'label', 'source', 'ip_address')
    list_filter = ('result', 'decoder_status', 'source')


admin.site.register(LabelDesign)
