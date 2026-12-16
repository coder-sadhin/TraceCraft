import os
import sys

from .local_settings import (
    SECRET_KEY,
    DEBUG,
    ALLOWED_HOSTS,
    DB_CONFIG,
    TEMPLATES_DIR,
    STATICFILES_DIR,
    STATIC_DIR,
    MEDIA_DIR,
    LOGS_DIR,
    EMAIL_HOST_USER,
    EMAIL_HOST_PASSWORD,
    DEFAULT_FROM_EMAIL,
    SITE_NAME,
)
from TraceCraft.logging import LOGGING

# Build paths inside the project like this: BASE_DIR / 'subdir'.
SETTINGS_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(SETTINGS_DIR)
TEMPLATES_DIR = os.getenv('TEMPLATES_DIR', TEMPLATES_DIR)
STATICFILES_DIR = os.getenv('STATICFILES_DIR', STATICFILES_DIR)
STATIC_DIR = os.getenv('STATIC_DIR', STATIC_DIR)
MEDIA_DIR = os.getenv('MEDIA_DIR', MEDIA_DIR)
LOGS_DIR = os.getenv('LOGS_DIR', LOGS_DIR)


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/4.0/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = SECRET_KEY
# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = DEBUG

ALLOWED_HOSTS = ALLOWED_HOSTS

SITE_NAME = SITE_NAME


# Application definition

DJANGO_APPS = [
    'jazzmin',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django_extensions',
]

THIRD_PARTY_APPS = []

LOCAL_APPS = [
    'customauth.apps.CustomauthConfig',
    'dashboard.apps.DashboardConfig',
    'marketplace.apps.MarketplaceConfig',
    'communication.apps.CommunicationConfig',
    'blockchain.apps.BlockchainConfig',
    'panel.apps.PanelConfig',
    'labels.apps.LabelsConfig',
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'customauth.middleware.AccountStatusMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'TraceCraft.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            TEMPLATES_DIR,
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'TraceCraft.context_processors.site',
                'TraceCraft.context_processors.marketplace',
            ],
        },
    },
]

WSGI_APPLICATION = 'TraceCraft.wsgi.application'

AUTH_USER_MODEL = 'customauth.User'


# Database
# https://docs.djangoproject.com/en/4.0/ref/settings/#databases

DATABASES = {'default': DB_CONFIG}


# Password validation
# https://docs.djangoproject.com/en/4.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.' 'UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.' 'MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.' 'CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.' 'NumericPasswordValidator',
    },
]

LOGIN_URL = 'customauth:login'
LOGIN_REDIRECT_URL = 'main:index'


# Internationalization
# https://docs.djangoproject.com/en/4.0/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True


# Django admin (Jazzmin) -------------------------------------------------------
# Brand palette shared with the storefront: ink #1f2433, clay #c25e3a,
# celadon #3fa99c, warm sand #f7f5f2. Styling lives in static/css/admin.css.
JAZZMIN_SETTINGS = {
    'site_title': f'{SITE_NAME} admin',
    'site_header': SITE_NAME,
    'site_brand': SITE_NAME,
    'site_logo': 'logo/tracecraft-mark.png',
    'site_icon': 'logo/tracecraft-mark.png',
    'login_logo': 'logo/tracecraft-mark@2x.png',
    'login_logo_dark': 'logo/tracecraft-mark@2x.png',
    'site_logo_classes': 'img-circle',
    'welcome_sign': 'Welcome back',
    'copyright': SITE_NAME,
    'search_model': 'customauth.User',
    'topmenu_links': [
        {'name': 'Dashboard', 'url': 'admin:index', 'permissions': ['customauth.view_user']},
        {'name': 'Admin console', 'url': 'panel:dashboard', 'permissions': ['customauth.view_user']},
        {'name': 'View site', 'url': 'main:index', 'new_window': True},
    ],
    'usermenu_links': [
        {'name': 'Profile', 'url': 'customauth:profile', 'icon': 'fas fa-user'},
        {'name': 'Admin console', 'url': 'panel:dashboard', 'icon': 'fas fa-sliders'},
    ],
    'show_sidebar': True,
    'navigation_expanded': False,
    'order_with_respect_to': ['marketplace', 'customauth', 'labels', 'blockchain', 'communication'],
    'icons': {
        'customauth': 'fas fa-users',
        'customauth.user': 'fas fa-user',
        'customauth.logentry': 'fas fa-list-check',
        'marketplace': 'fas fa-store',
        'marketplace.product': 'fas fa-mug-hot',
        'marketplace.productactivity': 'fas fa-wave-square',
        'marketplace.ownershiptransfer': 'fas fa-right-left',
        'marketplace.category': 'fas fa-tags',
        'marketplace.review': 'fas fa-star',
        'marketplace.wishlist': 'fas fa-heart',
        'marketplace.royaltypayment': 'fas fa-coins',
        'marketplace.platformsettings': 'fas fa-sliders',
        'labels': 'fas fa-shield-halved',
        'labels.securitylabel': 'fas fa-qrcode',
        'labels.scanrecord': 'fas fa-camera',
        'labels.labeldesign': 'fas fa-palette',
        'blockchain': 'fas fa-link',
        'blockchain.chainconfig': 'fas fa-gear',
        'blockchain.chaintoken': 'fas fa-key',
        'communication': 'fas fa-comments',
    },
    'default_icon_parents': 'fas fa-folder-open',
    'default_icon_children': 'fas fa-circle-notch',
    'related_modal_active': True,
    'custom_css': 'css/admin.css',
    'use_google_fonts_cdn': True,
    'show_ui_builder': False,
    'show_theme_chooser': False,
    'changeform_format': 'horizontal_tabs',
    'language_chooser': False,
}

JAZZMIN_UI_TWEAKS = {
    'navbar_small_text': False,
    'footer_small_text': True,
    'body_small_text': False,
    'brand_small_text': False,
    'brand_colour': '#1f2433',
    'accent': 'accent-primary',
    'navbar': 'navbar-white navbar-light',
    'no_navbar_border': True,
    'navbar_fixed': True,
    'layout_boxed': False,
    'footer_fixed': False,
    'sidebar_fixed': True,
    'sidebar': 'sidebar-dark-primary',
    'sidebar_nav_small_text': False,
    'sidebar_disable_expand': False,
    'sidebar_nav_child_indent': True,
    'sidebar_nav_compact_style': False,
    'sidebar_nav_legacy_style': False,
    'sidebar_nav_flat_style': True,
    'theme': 'litera',
    'default_theme_mode': 'light',
    'button_classes': {
        'primary': 'btn-primary',
        'secondary': 'btn-secondary',
        'info': 'btn-outline-secondary',
        'warning': 'btn-warning',
        'danger': 'btn-danger',
        'success': 'btn-primary',
    },
}


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/4.0/howto/static-files/

STATIC_URL = '/static/'
STATIC_ROOT = STATIC_DIR  # production, don't forget to run collectstatic
STATICFILES_DIRS = [
    STATICFILES_DIR,
]  # development environment

MEDIA_URL = '/media/'
MEDIA_ROOT = MEDIA_DIR

# Default primary key field type
# https://docs.djangoproject.com/en/4.0/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Logging ---------------------------------------------------------------------
# https://docs.djangoproject.com/en/3.1/topics/logging/

if os.getenv('DISABLE_LOGGING', False):  # for celery in jenkins ci only
    LOGGING_CONFIG = None
LOGGING = LOGGING  # logging.py


# In development, emails (confirmation / password reset links) are printed to
# the terminal instead of being sent. Set EMAIL_BACKEND to use real SMTP.
EMAIL_BACKEND = os.getenv(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend' if DEBUG else 'django.core.mail.backends.smtp.EmailBackend',
)
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = EMAIL_HOST_USER
EMAIL_HOST_PASSWORD = EMAIL_HOST_PASSWORD
DEFAULT_FROM_EMAIL = DEFAULT_FROM_EMAIL


# Marketplace -----------------------------------------------------------------
# Public base URL, used in QR codes and blockchain metadata when no request is
# available (seed data, management commands).
SITE_URL = os.getenv('SITE_URL', 'http://127.0.0.1:8000')
PRODUCTS_PER_PAGE = 12
DATA_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024 * 1024

# Blockchain ------------------------------------------------------------------
# These are only the initial values; afterwards everything is controlled from
# the admin panel (/admin/blockchain/) or `python manage.py chain ...`.
#   local    -> built-in hash-chained ledger (no setup needed)
#   ethereum -> Ganache / Ethereum node via Web3 (start with `npm run chain`)
BLOCKCHAIN_DEFAULT_MODE = os.getenv('BLOCKCHAIN_MODE', 'local')
BLOCKCHAIN_RPC_URL = os.getenv('BLOCKCHAIN_RPC_URL', 'http://127.0.0.1:8545')
BLOCKCHAIN_CHAIN_ID = int(os.getenv('BLOCKCHAIN_CHAIN_ID', 1337))
BLOCKCHAIN_CONFIRMATIONS = int(os.getenv('BLOCKCHAIN_CONFIRMATIONS', '1'))

# Invisible security labels ---------------------------------------------------
# Secret that scrambles the hidden code. Labels printed with one secret can
# only be decoded with the same secret: set it once (env LABEL_SECRET) and keep it.
LABEL_SECRET = os.getenv('LABEL_SECRET', 'tracecraft-labels-dev-secret-change-me')
# Print gate: a logo whose suitability score is below this cannot be used for a
# label (62 = "good" on the 0-100 design score). Admins can still force it.
LABEL_MIN_DESIGN_SCORE = int(os.getenv('LABEL_MIN_DESIGN_SCORE', '62'))

# Third-party verification API (v1): request signing, replay window and receipts.
API_RECEIPT_SECRET = os.getenv('API_RECEIPT_SECRET', LABEL_SECRET)
API_CLOCK_SKEW_SECONDS = int(os.getenv('API_CLOCK_SKEW_SECONDS', '300'))
API_RECEIPT_TTL_SECONDS = int(os.getenv('API_RECEIPT_TTL_SECONDS', '86400'))
# Public scan endpoints decode images on the CPU: cap requests per IP per minute.
LABEL_PUBLIC_RATE_LIMIT = int(os.getenv('LABEL_PUBLIC_RATE_LIMIT', '30'))
LABEL_API_RATE_LIMIT = int(os.getenv('LABEL_API_RATE_LIMIT', '60'))
DATA_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024

# Tests write uploads to a temporary folder, never to media/
TEST_RUNNER = 'TraceCraft.test_runner.TempMediaTestRunner'

# Security headers --------------------------------------------------------------
# Always on: harmless for local development.
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'SAMEORIGIN'  # the Django admin (Jazzmin) opens related-object popups in frames
SESSION_COOKIE_HTTPONLY = True
# HTTPS deployments: set HTTPS=1 (and CSRF_TRUSTED_ORIGINS=https://your.domain).
# Left off by default so `DEBUG=False` over plain http://127.0.0.1 still works.
if os.getenv('HTTPS', '0') == '1':
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.getenv('HSTS_SECONDS', 60 * 60 * 24 * 30))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# Set TRUST_X_FORWARDED_FOR=1 only when a reverse proxy (nginx, a load balancer) sets the header;
# without a proxy, clients could fake it to bypass rate limits.
TRUST_X_FORWARDED_FOR = os.getenv('TRUST_X_FORWARDED_FOR', '0') == '1'

CSRF_TRUSTED_ORIGINS = [o for o in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',') if o]

# Cache -------------------------------------------------------------------------
# Rate limits and API replay protection live in the cache, so every server process
# must share it. Local development / tests: in-memory. Production: Redis if REDIS_URL
# is set (pip install redis), otherwise a file cache shared by all workers on the host.
if os.getenv('REDIS_URL'):
    CACHES = {
        'default': {'BACKEND': 'django.core.cache.backends.redis.RedisCache', 'LOCATION': os.getenv('REDIS_URL')}
    }
elif not DEBUG and sys.argv[1:2] != ['test']:  # tests keep the in-memory cache
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache',
            'LOCATION': os.getenv('CACHE_DIR', os.path.join(BASE_DIR, 'cache_data')),
        }
    }
# security.W019: SAMEORIGIN is intentional (Jazzmin admin popups use frames).
# security.W021: HSTS preload is an irreversible opt-in; enable it yourself if you want it.
SILENCED_SYSTEM_CHECKS = ['security.W019', 'security.W021']
