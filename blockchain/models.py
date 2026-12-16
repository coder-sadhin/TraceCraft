from django.conf import settings
from django.db import models
from django.utils import timezone

NETWORK_LOCAL = 'local'
NETWORK_ETHEREUM = 'ethereum'
NETWORK_CHOICES = [
    (NETWORK_LOCAL, 'Local ledger (built-in)'),
    (NETWORK_ETHEREUM, 'Ethereum / Ganache'),
]


class ChainConfig(models.Model):
    """Singleton: which blockchain backend is active and how to reach it."""

    mode = models.CharField(max_length=20, choices=NETWORK_CHOICES, default=NETWORK_LOCAL)
    enabled = models.BooleanField(default=True, help_text='When off, nothing is minted or recorded on-chain.')
    auto_mint = models.BooleanField(default=True, help_text='Mint automatically when a product is approved.')

    # Ethereum settings
    rpc_url = models.CharField(max_length=255, default='http://127.0.0.1:8545')
    chain_id = models.PositiveIntegerField(default=1337)
    contract_address = models.CharField(max_length=42, blank=True, default='')
    deployer_address = models.CharField(max_length=42, blank=True, default='')
    deployed_at = models.DateTimeField(null=True, blank=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Chain configuration'
        verbose_name_plural = 'Chain configuration'

    def __str__(self):
        return f'Chain config ({self.get_mode_display()})'

    @classmethod
    def load(cls):
        obj, created = cls.objects.get_or_create(
            pk=1,
            defaults={
                'mode': getattr(settings, 'BLOCKCHAIN_DEFAULT_MODE', NETWORK_LOCAL),
                'rpc_url': getattr(settings, 'BLOCKCHAIN_RPC_URL', 'http://127.0.0.1:8545'),
                'chain_id': getattr(settings, 'BLOCKCHAIN_CHAIN_ID', 1337),
            },
        )
        return obj

    @property
    def is_contract_deployed(self):
        return bool(self.contract_address)


class Wallet(models.Model):
    """A custodial address for each user, used as on-chain owner identity."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='wallet')
    address = models.CharField(max_length=42, unique=True)
    private_key_encrypted = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f'{self.user} — {self.address[:10]}…'

    @property
    def short_address(self):
        return f'{self.address[:6]}…{self.address[-4:]}'


class LedgerBlock(models.Model):
    """One block of the built-in hash-chained ledger (local mode).

    block_hash = sha256(index | timestamp | action | payload | previous_hash).
    Changing any stored field breaks the chain, which `verify_ledger` detects.
    """

    ACTION_GENESIS = 'genesis'
    ACTION_MINT = 'mint'
    ACTION_TRANSFER = 'transfer'
    ACTION_LABEL = 'label'
    ACTION_CHOICES = [
        (ACTION_GENESIS, 'Genesis'),
        (ACTION_MINT, 'Mint'),
        (ACTION_TRANSFER, 'Transfer'),
        (ACTION_LABEL, 'Security label'),
    ]

    index = models.PositiveIntegerField(unique=True)
    timestamp = models.CharField(max_length=40)  # ISO string, hashed verbatim
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    payload = models.JSONField(default=dict)
    previous_hash = models.CharField(max_length=66)
    block_hash = models.CharField(max_length=66, unique=True)
    tx_hash = models.CharField(max_length=66, unique=True)

    class Meta:
        ordering = ['index']

    def __str__(self):
        return f'Block #{self.index} ({self.action})'


class ChainToken(models.Model):
    """A product minted (or waiting to be minted) on one network."""

    STATUS_PENDING = 'pending'
    STATUS_MINTED = 'minted'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = [(STATUS_PENDING, 'Pending'), (STATUS_MINTED, 'Minted'), (STATUS_FAILED, 'Failed')]

    product = models.ForeignKey('marketplace.Product', on_delete=models.CASCADE, related_name='chain_tokens')
    network = models.CharField(max_length=20, choices=NETWORK_CHOICES)
    token_id = models.PositiveIntegerField(null=True, blank=True)
    contract_address = models.CharField(max_length=42, blank=True, default='')
    metadata_uri = models.CharField(max_length=500, blank=True, default='')
    transaction_hash = models.CharField(max_length=66, blank=True, default='')
    block_number = models.PositiveIntegerField(null=True, blank=True)
    current_owner_address = models.CharField(max_length=42, blank=True, default='')
    creator_address = models.CharField(max_length=42, blank=True, default='')

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    last_error = models.TextField(blank=True, default='')
    attempts = models.PositiveIntegerField(default=0)
    minted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['product', 'network'], name='uq_token_product_network'),
            models.UniqueConstraint(
                fields=['network', 'token_id'],
                condition=models.Q(token_id__isnull=False),
                name='uq_token_network_token_id',
            ),
        ]

    def __str__(self):
        return f'Token {self.token_id or "?"} ({self.network}) for {self.product.unique_code}'

    @property
    def is_minted(self):
        return self.status == self.STATUS_MINTED


class ChainTransfer(models.Model):
    """An ownership transfer recorded (or waiting to be recorded) on-chain."""

    STATUS_PENDING = 'pending'
    STATUS_CONFIRMED = 'confirmed'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = [(STATUS_PENDING, 'Pending'), (STATUS_CONFIRMED, 'Confirmed'), (STATUS_FAILED, 'Failed')]

    token = models.ForeignKey(ChainToken, on_delete=models.CASCADE, related_name='transfers')
    ownership_transfer = models.ForeignKey(
        'marketplace.OwnershipTransfer', null=True, blank=True, on_delete=models.SET_NULL, related_name='chain_records'
    )
    from_address = models.CharField(max_length=42)
    to_address = models.CharField(max_length=42)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    transaction_hash = models.CharField(max_length=66, blank=True, default='')
    block_number = models.PositiveIntegerField(null=True, blank=True)
    gas_used = models.PositiveIntegerField(null=True, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    last_error = models.TextField(blank=True, default='')
    attempts = models.PositiveIntegerField(default=0)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['ownership_transfer'],
                condition=models.Q(ownership_transfer__isnull=False),
                name='uq_chain_transfer_ownership',
            ),
        ]

    def __str__(self):
        return f'Chain transfer {self.transaction_hash[:14] or "(pending)"}'
