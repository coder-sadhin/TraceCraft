from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Usermanager(BaseUserManager):
    """User manager for user model"""

    def _create_user(self, email, password, **extra_fields):
        """Create and save a user with given email and password"""
        if not email:
            raise ValueError('Email must be set')
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)  # Encrypt password
        user.save(using=self._db)  # safe for multiple databases
        return user

    def get_by_natural_key(self, username):
        """Case-insensitive email lookup used by authenticate()"""
        return self.get(**{f'{self.model.USERNAME_FIELD}__iexact': username})

    def create_user(self, email, password=None, **extra_fields):
        """Create and save a user with given email and password"""
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        return self._create_user(email, password, **extra_fields)

    def create_staffuser(self, email, password, **extra_fields):
        """Create and save a staff user with given email and password"""
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password, **extra_fields):
        """Create and save a superuser with given email and password"""
        extra_fields.setdefault('verified_email', True)
        extra_fields.setdefault('accepted_terms', True)
        extra_fields.setdefault('read_terms', True)
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', User.ROLE_ADMIN)
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    ROLE_USER = 'user'
    ROLE_MODERATOR = 'moderator'
    ROLE_ADMIN = 'admin'
    ROLE_CHOICES = [
        (ROLE_USER, 'User'),
        (ROLE_MODERATOR, 'Moderator'),
        (ROLE_ADMIN, 'Admin'),
    ]

    email = models.CharField(_("Email Address"), max_length=255, unique=True, db_index=True)
    username = models.CharField(_("Username"), max_length=80, unique=True, null=True, blank=True)
    role = models.CharField(_("Role"), max_length=20, choices=ROLE_CHOICES, default=ROLE_USER)
    suspended_until = models.DateTimeField(null=True, blank=True)
    suspension_reason = models.TextField(blank=True, default='')

    is_staff = models.BooleanField(_("Staff Status"), default=False)
    is_active = models.BooleanField(_("Active Status"), default=True)
    disabled_by_admin = models.BooleanField(default=False)
    accepted_terms = models.BooleanField(_("accepted terms"), default=False)
    read_terms = models.BooleanField(_("terms read"), default=False)
    date_joined = models.DateTimeField(_("Date Joined"), auto_now_add=True)
    last_updated = models.DateTimeField(_("Last Updated"), auto_now=True)
    email_token = models.CharField(max_length=255, null=True, blank=True, verbose_name=_("email token"))
    email_token_created_at = models.DateTimeField(null=True, blank=True)
    password_reset_token = models.CharField(
        max_length=255, null=True, blank=True, verbose_name=_("password reset token")
    )
    password_reset_token_created_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_("password reset token created at")
    )
    additional_email = models.EmailField(_("additional email address"), null=True, blank=True)
    verified_email = models.BooleanField(default=False)

    objects = Usermanager()  # Custom user manager

    USERNAME_FIELD = "email"

    def __str__(self):
        return self.username or self.email

    # --- marketplace helpers -------------------------------------------------
    @property
    def is_admin(self):
        return self.role == self.ROLE_ADMIN or self.is_superuser

    @property
    def is_suspended(self):
        return bool(self.suspended_until and self.suspended_until > timezone.now())

    @property
    def display_name(self):
        return self.username or self.email.split('@')[0]

    @property
    def initial(self):
        return (self.display_name[:1] or '?').upper()

    @property
    def avatar_url(self):
        profile = getattr(self, 'profile', None)
        if profile and profile.avatar:
            return profile.avatar.url
        return ''
