import random
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

User = settings.AUTH_USER_MODEL
TWO_PLACES = Decimal('0.01')


def money(value):
    return Decimal(value or 0).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


class PlatformSettings(models.Model):
    """Singleton row holding platform-wide settings editable from the admin panel."""

    platform_fee_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('3.00'))
    default_royalty_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('5.00'))
    # Off by default: new accounts are usable immediately. When on, registration emails
    # a confirmation link and the account stays inactive until it is opened.
    require_email_verification = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Platform settings'
        verbose_name_plural = 'Platform settings'

    def __str__(self):
        return 'Platform settings'

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True, default='')
    icon = models.CharField(
        max_length=50, blank=True, default='fa-shapes', help_text='Font Awesome icon class, e.g. fa-mug-hot'
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Categories'

    def __str__(self):
        return self.name

    def product_count(self):
        return self.products.filter(is_listed=True).count()


class Product(models.Model):
    TYPE_PHYSICAL = 'physical'
    TYPE_DIGITAL = 'digital'
    TYPE_CHOICES = [(TYPE_PHYSICAL, 'Physical Item'), (TYPE_DIGITAL, 'Digital Asset')]

    STATUS_PENDING_APPROVAL = 'pending_approval'
    STATUS_ACTIVE = 'active'
    STATUS_PENDING_SALE = 'pending_sale'
    STATUS_SOLD = 'sold'
    STATUS_INACTIVE = 'inactive'
    STATUS_ARCHIVED = 'archived'
    STATUS_REJECTED = 'rejected'
    STATUS_CHOICES = [
        (STATUS_PENDING_APPROVAL, 'Pending approval'),
        (STATUS_ACTIVE, 'Active'),
        (STATUS_PENDING_SALE, 'Pending sale'),
        (STATUS_SOLD, 'Sold'),
        (STATUS_INACTIVE, 'Inactive'),
        (STATUS_ARCHIVED, 'Archived'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    CONDITION_CHOICES = [
        ('new', 'New'),
        ('like_new', 'Like New'),
        ('good', 'Good'),
        ('fair', 'Fair'),
        ('poor', 'Poor'),
    ]
    CLAY_CHOICES = [
        ('', '—'),
        ('porcelain', 'Porcelain'),
        ('stoneware', 'Stoneware'),
        ('earthenware', 'Earthenware'),
        ('terracotta', 'Terracotta'),
        ('raku', 'Raku clay'),
        ('other', 'Other'),
    ]
    FIRING_CHOICES = [
        ('', '—'),
        ('electric', 'Electric kiln'),
        ('gas', 'Gas kiln'),
        ('wood', 'Wood-fired'),
        ('raku', 'Raku firing'),
        ('pit', 'Pit / smoke fired'),
        ('soda', 'Soda / salt fired'),
    ]

    unique_code = models.CharField(max_length=50, unique=True, db_index=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, default='')
    product_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=TYPE_PHYSICAL)
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.SET_NULL, related_name='products')

    creator = models.ForeignKey(User, on_delete=models.PROTECT, related_name='created_products')
    current_owner = models.ForeignKey(User, on_delete=models.PROTECT, related_name='owned_products')

    is_listed = models.BooleanField(default=False, db_index=True)
    is_approved = models.BooleanField(default=False, db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING_APPROVAL, db_index=True)

    current_price = models.DecimalField(max_digits=10, decimal_places=2)
    original_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    royalty_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('5.00'))

    condition = models.CharField(max_length=50, choices=CONDITION_CHOICES, default='new')
    condition_description = models.TextField(blank=True, default='')

    # Ceramic details
    clay_body = models.CharField(max_length=30, choices=CLAY_CHOICES, blank=True, default='')
    glaze = models.CharField(max_length=120, blank=True, default='')
    firing_technique = models.CharField(max_length=30, choices=FIRING_CHOICES, blank=True, default='')
    makers_mark = models.CharField("Maker's mark", max_length=120, blank=True, default='')

    digital_file = models.FileField(upload_to='digital/', null=True, blank=True)
    qr_code = models.ImageField(upload_to='qrcodes/', null=True, blank=True)

    dimensions = models.CharField(max_length=100, blank=True, default='')
    weight = models.CharField(max_length=50, blank=True, default='')
    location = models.CharField(max_length=100, blank=True, default='')

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    listed_at = models.DateTimeField(null=True, blank=True)
    sold_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.unique_code}: {self.name}'

    # --- helpers ---------------------------------------------------------------
    @staticmethod
    def generate_unique_code():
        year = timezone.now().year
        while True:
            code = f'TC-{year}-{random.randint(1000, 9999)}'
            if not Product.objects.filter(unique_code=code).exists():
                return code

    def get_absolute_url(self):
        return reverse('products:detail', args=[self.unique_code])

    def get_trace_url(self):
        return reverse('main:trace', args=[self.unique_code])

    @property
    def image_urls(self):
        """Public image URLs: the invisibly certified display copy when available."""
        return [img.display_url for img in self.images.all() if img.image]

    @property
    def main_image(self):
        urls = self.image_urls
        return urls[0] if urls else ''

    def get_ownership_history(self):
        return (
            self.transfers.filter(status=OwnershipTransfer.STATUS_COMPLETED)
            .select_related('from_user', 'to_user')
            .order_by('transfer_date')
        )

    @property
    def is_available(self):
        return self.is_approved and self.is_listed

    def average_rating(self):
        return self.reviews.aggregate(avg=models.Avg('rating'))['avg'] or 0

    def chain_token(self):
        """The blockchain token for this product on the active network (or None)."""
        from blockchain.services import current_token

        return current_token(self)


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='products/')  # the seller's original, never modified
    # copy shown on the site, carrying an invisible certificate (see labels.image_services)
    display_image = models.ImageField(upload_to='products/certified/', null=True, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['position', 'id']

    def __str__(self):
        return f'Image {self.position} of {self.product.unique_code}'

    @property
    def original_url(self):
        return reverse('labels:product_original_image', args=[self.product.unique_code, self.pk])

    @property
    def display_url(self):
        # Always through the permission-checked view: display copies live under
        # certified/, which is not a public media folder (personal certificate files
        # share that prefix), so a direct .url would 404 behind the media allowlist.
        return reverse('labels:product_display_image', args=[self.product.unique_code, self.pk])


class OwnershipTransfer(models.Model):
    STATUS_PENDING_PAYMENT = 'pending_payment'
    STATUS_PENDING_VERIFICATION = 'pending_verification'
    STATUS_COMPLETED = 'completed'
    STATUS_REJECTED = 'rejected'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_PENDING_PAYMENT, 'Pending payment'),
        (STATUS_PENDING_VERIFICATION, 'Pending verification'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_REJECTED, 'Rejected'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='transfers')
    from_user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='transfers_from')
    to_user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='transfers_to')

    sale_price = models.DecimalField(max_digits=10, decimal_places=2)
    royalty_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    royalty_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    platform_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    platform_fee_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('3.00'))

    payment_receipt = models.FileField(upload_to='receipts/', null=True, blank=True)
    payment_method = models.CharField(max_length=50, default='bank_transfer')

    seller_paid = models.BooleanField(default=False)
    seller_paid_at = models.DateTimeField(null=True, blank=True)
    seller_paid_notes = models.TextField(blank=True, default='')

    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_PENDING_PAYMENT, db_index=True)

    tracking_number = models.CharField(max_length=100, blank=True, default='')
    shipping_carrier = models.CharField(max_length=50, blank=True, default='')
    shipping_status = models.CharField(max_length=20, blank=True, default='')

    download_token = models.CharField(max_length=255, blank=True, default='')
    download_expires = models.DateTimeField(null=True, blank=True)

    verification_notes = models.TextField(blank=True, default='')

    transfer_date = models.DateTimeField(default=timezone.now)
    verified_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Transfer #{self.pk}: {self.product.unique_code}'

    @property
    def is_resale(self):
        return self.from_user_id != self.product.creator_id

    def seller_receives(self):
        result = money(self.sale_price) - money(self.royalty_amount) - money(self.platform_fee)
        return max(result, Decimal('0.00'))

    def is_pending_seller_payout(self):
        return self.status == self.STATUS_COMPLETED and not self.seller_paid

    def chain_transfer(self):
        return self.chain_records.order_by('-id').first()

    def has_blockchain_record(self):
        rec = self.chain_transfer()
        return bool(rec and rec.status == 'confirmed')


class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='reviews')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reviews')
    rating = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=200, blank=True, default='')
    body = models.TextField(blank=True, default='')
    is_approved = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['product', 'user'], name='unique_review')]

    def __str__(self):
        return f'Review {self.pk} by {self.user}'


class Wishlist(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='wishlist_items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='wishlist_entries')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['user', 'product'], name='uq_user_product_wishlist')]

    def __str__(self):
        return f'{self.user} ♥ {self.product.unique_code}'


class RoyaltyPayment(models.Model):
    STATUS_CHOICES = [('pending', 'Pending'), ('paid', 'Paid'), ('failed', 'Failed')]

    creator = models.ForeignKey(User, on_delete=models.CASCADE, related_name='royalty_payments')
    transfer = models.ForeignKey(OwnershipTransfer, on_delete=models.CASCADE, related_name='royalty_payments')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_method = models.CharField(max_length=50, blank=True, default='')
    reference = models.CharField(max_length=255, blank=True, default='')
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Royalty #{self.pk} ¥{self.amount}'


class ProductActivity(models.Model):
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL, related_name='activities')
    activity_type = models.CharField(max_length=50, db_index=True)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='activities')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True, default='')
    activity_data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Product activities'

    def __str__(self):
        return self.activity_type
