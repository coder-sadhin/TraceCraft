import secrets
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from labels.watermark.codec import CODE_DIGITS

User = settings.AUTH_USER_MODEL


CALIBRATION_PREFIX = '99'
IMAGE_PREFIX = '98'  # certified product-image codes
CALIBRATION_STRENGTHS = [3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]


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


def calibration_code(strength: float) -> str:
    """Deterministic code for the calibration label printed at `strength` (e.g. 5.0 -> 99050000000x)."""
    body = f'{CALIBRATION_PREFIX}{int(round(strength * 10)):03d}000000'
    return body + luhn_digit(body)


def calibration_strength(code: str):
    for s in CALIBRATION_STRENGTHS:
        if calibration_code(s) == code:
            return s
    return None


def luhn_valid(code: str) -> bool:
    return len(code) == CODE_DIGITS and code.isdigit() and luhn_digit(code[:-1]) == code[-1]


class LabelDesign(models.Model):
    """A designated logo that codes are hidden in (the built-in emblem or an uploaded logo)."""

    name = models.CharField(max_length=100)
    image = models.ImageField(upload_to='labels/designs/')  # always the prepared 512x512 RGB reference
    source_image = models.ImageField(upload_to='labels/designs/source/', null=True, blank=True)
    strength = models.FloatField(
        default=5.0, help_text='Hidden signal strength (Cb levels). Higher = more robust, lower = more invisible.'
    )
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    analysis = models.JSONField(default=dict, blank=True)  # suitability: keypoints, usable area, texture, score
    self_test = models.JSONField(default=dict, blank=True)  # simulated print+photo decode results
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-is_default', 'name']

    def __str__(self):
        return self.name

    @classmethod
    def default(cls):
        return (
            cls.objects.filter(is_default=True, is_active=True).first()
            or cls.objects.filter(is_active=True).order_by('pk').first()
            or cls.objects.order_by('pk').first()
        )

    @property
    def verdict(self):
        return self.analysis.get('verdict', 'unknown')

    def make_default(self):
        LabelDesign.objects.exclude(pk=self.pk).update(is_default=False)
        self.is_default, self.is_active = True, True
        self.save(update_fields=['is_default', 'is_active'])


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
    payload = models.JSONField(default=dict, blank=True)  # what the hidden payload carries (version, hash, day)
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
            if code.startswith((CALIBRATION_PREFIX, IMAGE_PREFIX)):  # reserved namespaces
                continue
            if not cls.objects.filter(code=code).exists():
                return code


class ScanRecord(models.Model):
    RESULT_GENUINE = 'genuine'
    RESULT_SUSPICIOUS = 'suspicious'
    RESULT_NOT_GENUINE = 'not_genuine'
    RESULT_UNKNOWN = 'unknown_code'
    RESULT_UNREADABLE = 'unreadable'
    RESULT_CALIBRATION = 'calibration'
    RESULT_CHOICES = [
        (RESULT_GENUINE, 'Genuine'),
        (RESULT_SUSPICIOUS, 'Suspicious'),
        (RESULT_NOT_GENUINE, 'Not genuine (no hidden code)'),
        (RESULT_UNKNOWN, 'Unknown code'),
        (RESULT_UNREADABLE, 'Unreadable photo'),
        (RESULT_CALIBRATION, 'Calibration test label'),
    ]
    SOURCE_CHOICES = [('web', 'Verify page'), ('api', 'API'), ('lab', 'Decoder lab')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    label = models.ForeignKey(SecurityLabel, null=True, blank=True, on_delete=models.SET_NULL, related_name='scans')
    image = models.ImageField(upload_to='labels/scans/%Y/%m/')
    overlay = models.ImageField(upload_to='labels/overlays/%Y/%m/', null=True, blank=True)  # damage map
    cell_integrity = models.FloatField(default=0)  # % of the 1024 cells that carried the code correctly
    result = models.CharField(max_length=20, choices=RESULT_CHOICES)
    decoder_status = models.CharField(max_length=20)  # ok | not_encoded | error
    error_code = models.CharField(max_length=30, blank=True, default='')
    photo_count = models.PositiveSmallIntegerField(default=1)
    design = models.ForeignKey(LabelDesign, null=True, blank=True, on_delete=models.SET_NULL, related_name='scans')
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


class EvaluationRun(models.Model):
    """One run of the automated robustness / invisibility evaluation suite."""

    STATUS_CHOICES = [('running', 'Running'), ('done', 'Done'), ('failed', 'Failed')]

    design = models.ForeignKey(LabelDesign, null=True, on_delete=models.SET_NULL, related_name='evaluations')
    samples = models.PositiveSmallIntegerField(default=6)
    strength = models.FloatField(default=5.0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='running')
    progress = models.PositiveSmallIntegerField(default=0)  # 0..100
    current_step = models.CharField(max_length=120, blank=True, default='')
    results = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default='')
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f'Evaluation {self.started_at:%Y-%m-%d %H:%M} ({self.status})'

    @property
    def duration(self):
        end = self.finished_at or timezone.now()
        return int((end - self.started_at).total_seconds())


def certificate_upload_path(instance, filename):
    """Public display copies live under products/certified/ (shown on the shop);
    personal downloads live under certified/ (served only through permission-checked views)."""
    folder = 'products/certified' if instance.kind == ImageCertificate.KIND_DISPLAY else 'certified'
    return f'{folder}/{filename}'


class ImageCertificate(models.Model):
    """An invisible certificate hidden in a copy of a product photo.

    kind='display'  : the copy shown on the website (one per photo)
    kind='download' : a personal copy downloaded by a user or visitor (traceable to them)
    The certificate keeps a snapshot of the product and the path of the original photo,
    so it can still be verified after the photo or the listing is removed.
    """

    KIND_DISPLAY = 'display'
    KIND_DOWNLOAD = 'download'
    KIND_CHOICES = [(KIND_DISPLAY, 'Website display copy'), (KIND_DOWNLOAD, 'Downloaded copy')]
    ROLE_CHOICES = [('creator', 'Potter'), ('owner', 'Owner'), ('admin', 'Admin'), ('user', 'Member'),
                    ('visitor', 'Visitor')]  # fmt: skip

    code = models.CharField(max_length=CODE_DIGITS, unique=True)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    product_image = models.ForeignKey('marketplace.ProductImage', null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name='certificates')  # fmt: skip
    product = models.ForeignKey('marketplace.Product', null=True, blank=True, on_delete=models.SET_NULL,
                                related_name='image_certificates')  # fmt: skip
    product_code = models.CharField(max_length=50)
    product_name = models.CharField(max_length=200)
    reference_name = models.CharField(max_length=255)  # storage path of the ORIGINAL photo
    encoded_file = models.FileField(upload_to=certificate_upload_path, blank=True)
    quality = models.JSONField(default=dict, blank=True)
    downloaded_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name='image_downloads')  # fmt: skip
    downloader_role = models.CharField(max_length=10, choices=ROLE_CHOICES, blank=True, default='')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    download_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['product_image'], condition=Q(kind='display'), name='one_display_cert')
        ]

    def __str__(self):
        return f'{self.get_kind_display()} {self.code} ({self.product_code})'

    @classmethod
    def generate_code(cls):
        while True:
            body = IMAGE_PREFIX + f'{secrets.randbelow(10 ** (CODE_DIGITS - 3)):0{CODE_DIGITS - 3}d}'
            code = body + luhn_digit(body)
            if not cls.objects.filter(code=code).exists():
                return code

    def public_source(self):
        """Who this copy came from, as shown to the public (no personal data for ordinary users)."""
        if self.kind == self.KIND_DISPLAY:
            return 'the official TraceCraft listing'
        if self.downloader_role in ('creator', 'owner') and self.downloaded_by:
            profile = getattr(self.downloaded_by, 'profile', None)
            name = (profile.name if profile and profile.name else None) or self.downloaded_by.display_name
            return f'{self.get_downloader_role_display().lower()} {name}'
        return 'a TraceCraft member' if self.downloaded_by_id else 'a website visitor'


class ImageCheck(models.Model):
    """One verification of an uploaded image."""

    STATUS_CERTIFIED = 'certified'
    STATUS_EDITED = 'edited'
    STATUS_UNCERTIFIED = 'uncertified'
    STATUS_UNKNOWN = 'unknown_code'
    STATUS_NOT_FOUND = 'not_found'
    STATUS_ERROR = 'error'
    STATUS_CHOICES = [
        (STATUS_CERTIFIED, 'Certified TraceCraft image'),
        (STATUS_EDITED, 'Edited copy'),
        (STATUS_UNCERTIFIED, 'Uncertified copy'),
        (STATUS_UNKNOWN, 'Unknown certificate'),
        (STATUS_NOT_FOUND, 'Not a TraceCraft image'),
        (STATUS_ERROR, 'Unreadable image'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    image = models.ImageField(upload_to='image-checks/%Y/%m/')
    overlay = models.ImageField(upload_to='image-checks/%Y/%m/', null=True, blank=True)
    certificate = models.ForeignKey(ImageCertificate, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='checks')  # fmt: skip
    product = models.ForeignKey('marketplace.Product', null=True, blank=True, on_delete=models.SET_NULL,
                                related_name='image_checks')  # fmt: skip
    matched_reference = models.CharField(max_length=255, blank=True, default='')
    decoded_code = models.CharField(max_length=CODE_DIGITS, blank=True, default='')
    error_code = models.CharField(max_length=30, blank=True, default='')
    match_method = models.CharField(max_length=20, blank=True, default='')
    presence = models.FloatField(default=0)
    coverage = models.FloatField(default=0)
    edited_fraction = models.FloatField(default=0)
    regions = models.JSONField(default=list, blank=True)
    also_matches = models.JSONField(default=list, blank=True)  # product codes of look-alike photos
    details = models.JSONField(default=dict, blank=True)
    elapsed_ms = models.PositiveIntegerField(default=0)
    source = models.CharField(max_length=10, default='web')
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='image_checks')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Image check {self.created_at:%Y-%m-%d %H:%M} {self.status}'

    def get_absolute_url(self):
        return reverse('labels:image_result', args=[self.pk])


class ApiClient(models.Model):
    """A third-party integration allowed to call the signed verification API (v1)."""

    name = models.CharField(max_length=100)
    key_id = models.CharField(max_length=32, unique=True)
    secret = models.CharField(max_length=64)
    is_active = models.BooleanField(default=True)
    rate_limit_per_minute = models.PositiveSmallIntegerField(default=60)
    request_count = models.PositiveIntegerField(default=0)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.key_id})'

    def save(self, *args, **kwargs):
        if not self.key_id:
            self.key_id = secrets.token_hex(8)
        if not self.secret:
            self.secret = secrets.token_hex(32)
        super().save(*args, **kwargs)

    @classmethod
    def generate(cls, name, rate_limit=60):
        return cls.objects.create(
            name=name[:100],
            key_id=secrets.token_hex(8),
            secret=secrets.token_hex(32),
            rate_limit_per_minute=rate_limit,
        )


class ApiNonce(models.Model):
    """Database replay guard used when Redis is not configured."""

    key_id = models.CharField(max_length=80)
    nonce = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['key_id', 'nonce'], name='uq_api_client_nonce')]


class RateBucket(models.Model):
    """One atomic fixed-window counter, shared by every web worker."""

    key = models.CharField(max_length=64, unique=True)
    count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
