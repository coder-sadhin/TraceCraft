from django.contrib import admin

from blockchain.models import ChainConfig, ChainToken, ChainTransfer, LedgerBlock, Wallet


@admin.register(ChainToken)
class ChainTokenAdmin(admin.ModelAdmin):
    list_display = ('product', 'network', 'token_id', 'status', 'transaction_hash', 'minted_at')
    list_filter = ('network', 'status')


@admin.register(ChainTransfer)
class ChainTransferAdmin(admin.ModelAdmin):
    list_display = ('token', 'from_address', 'to_address', 'status', 'block_number', 'confirmed_at')
    list_filter = ('status',)


@admin.register(LedgerBlock)
class LedgerBlockAdmin(admin.ModelAdmin):
    """Editable on purpose: changing a block here and then running
    'Verify chain' demonstrates tamper detection."""

    list_display = ('index', 'action', 'timestamp', 'block_hash')
    list_filter = ('action',)


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ('user', 'address', 'created_at')
    exclude = ('private_key_encrypted',)


admin.site.register(ChainConfig)
