import secrets
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from labels.watermark.codec import CODE_DIGITS

User = settings.AUTH_USER_MODEL


def luhn_digit(digits: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return str((10 - total % 10) % 10)


def luhn_valid(code: str) -> bool:
    return len(code) == CODE_DIGITS and code.isdigit() and luhn_digit(code[:-1]) == code[-1]


class LabelDesign(models.Model):
    """The designated logo that codes are hidden in."""

    name = models.CharField(max_length=100)
    image = models.ImageField(upload_to='labels/designs/')
    strength = models.FloatField(
        default=5.0, help_text='Hidden signal strength (Cb levels). Higher = more robust, ' 'lower = more invisible.'
    )
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return self.name

    @classmethod
    def default(cls):
        return cls.objects.filter(is_default=True).first() or cls.objects.order_by('pk').first()


class SecurityLabel(models.Model):
    STATUS_ISSUED = 'issued'
    STATUS_PRINTED = 'printed'
    STATUS_REVOKED = 'revoked'
    STATUS_CHOICES = [(STATUS_ISSUED, 'Issued'), (STATUS_PRINTED, 'Printed'), (STATUS_REVOKED, 'Revoked')]

    code = models.CharField(max_length=CODE_DIGITS, unique=True)
    product = models.ForeignKey('marketplace.Product', on_delete=models.PROTECT, related_name='security_labels')
    design = models.ForeignKey(LabelDesign, on_delete=models.PROTECT, related_name='labels')
    encoded_image = models.ImageField(upload_to='labels/encoded/')
    strength = models.FloatField(default=5.0)
    quality = models.JSONField(default=dict, blank=True)  # psnr / ssim / delta-E vs the original logo
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ISSUED)
    issued_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='issued_labels')
    created_at = models.DateTimeField(default=timezone.now)
    printed_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoke_reason = models.CharField(max_length=255, blank=True, default='')

    # blockchain anchor of sha256(code|product code)
    anchor_hash = models.CharField(max_length=66, blank=True, default='')
    anchor_tx = models.CharField(max_length=66, blank=True, default='')
    anchor_network = models.CharField(max_length=20, blank=True, default='')

    scan_count = models.PositiveIntegerField(default=0)
    last_scanned_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['product'], condition=~Q(status='revoked'), name='one_active_label_per_item'
            )
        ]

    def __str__(self):
        return f'{self.formatted_code} ({self.product.unique_code})'

    @property
    def formatted_code(self):
        return f'{self.code[:4]} {self.code[4:8]} {self.code[8:]}'

    @property
    def is_active(self):
        return self.status != self.STATUS_REVOKED

    def get_absolute_url(self):
        return reverse('labels:detail', args=[self.pk])

    @classmethod
    def generate_code(cls):
        while True:
            body = str(secrets.randbelow(9 * 10 ** (CODE_DIGITS - 2)) + 10 ** (CODE_DIGITS - 2))
            code = body + luhn_digit(body)
            if not cls.objects.filter(code=code).exists():
                return code


class ScanRecord(models.Model):
    RESULT_GENUINE = 'genuine'
    RESULT_SUSPICIOUS = 'suspicious'
    RESULT_NOT_GENUINE = 'not_genuine'
    RESULT_UNKNOWN = 'unknown_code'
    RESULT_UNREADABLE = 'unreadable'
    RESULT_CHOICES = [
        (RESULT_GENUINE, 'Genuine'),
        (RESULT_SUSPICIOUS, 'Suspicious'),
        (RESULT_NOT_GENUINE, 'Not genuine (no hidden code)'),
        (RESULT_UNKNOWN, 'Unknown code'),
        (RESULT_UNREADABLE, 'Unreadable photo'),
    ]
    SOURCE_CHOICES = [('web', 'Verify page'), ('api', 'API'), ('lab', 'Decoder lab')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    label = models.ForeignKey(SecurityLabel, null=True, blank=True, on_delete=models.SET_NULL, related_name='scans')
    image = models.ImageField(upload_to='labels/scans/%Y/%m/')
    result = models.CharField(max_length=20, choices=RESULT_CHOICES)
    decoder_status = models.CharField(max_length=20)  # ok | not_encoded | error
    decoded_code = models.CharField(max_length=CODE_DIGITS, blank=True, default='')
    expected_code = models.CharField(max_length=CODE_DIGITS, blank=True, default='')  # lab tests
    message = models.CharField(max_length=255, blank=True, default='')
    reasons = models.JSONField(default=list, blank=True)
    presence = models.FloatField(default=0)
    confidence = models.FloatField(default=0)
    details = models.JSONField(default=dict, blank=True)
    elapsed_ms = models.PositiveIntegerField(default=0)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default='web')
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='label_scans')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Scan {self.created_at:%Y-%m-%d %H:%M} {self.result}'

    def get_absolute_url(self):
        return reverse('labels:verify_result', args=[self.pk])

    @property
    def lab_correct(self):
        if not self.expected_code:
            return None
        return self.decoded_code == self.expected_code
