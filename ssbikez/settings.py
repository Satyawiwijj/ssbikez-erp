"""
Django settings for ssbikez project.
"""

import os
from pathlib import Path

import dj_database_url

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# SECURITY — move all secrets to environment variables in production
# ---------------------------------------------------------------------------

_DEFAULT_SECRET = 'dev-secret-key-ssbikez-change-in-production'
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', _DEFAULT_SECRET)

# Defaults to False (not True) so a deployment that forgets to set this env
# var fails safe -- it hits the misconfiguration guard below instead of
# silently running in DEBUG mode with the hardcoded default SECRET_KEY.
# Local dev must explicitly set DEBUG=True to opt into the console email
# backend and relaxed cookie settings.
DEBUG = os.environ.get('DEBUG', 'False') == 'True'

ALLOWED_HOSTS = os.environ.get(
    'ALLOWED_HOSTS',
    'localhost,127.0.0.1'
).split(',')

# Catch dangerous production misconfigurations at startup
if not DEBUG:
    if SECRET_KEY == _DEFAULT_SECRET:
        raise RuntimeError(
            'DJANGO_SECRET_KEY environment variable must be set in production. '
            'Generate one with: python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"'
        )
    _prod_hosts = [h for h in ALLOWED_HOSTS if h not in ('localhost', '127.0.0.1', '')]
    if not _prod_hosts:
        raise RuntimeError(
            'ALLOWED_HOSTS must include your production domain when DEBUG=False.'
        )

# Security headers
X_FRAME_OPTIONS             = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
CSRF_COOKIE_SECURE          = not DEBUG   # True in production (HTTPS), False in dev
SESSION_COOKIE_SECURE       = not DEBUG   # same

# Render / reverse-proxy settings
CSRF_TRUSTED_ORIGINS = os.environ.get(
    'CSRF_TRUSTED_ORIGINS',
    'http://localhost:8000,http://127.0.0.1:8000'
).split(',')

SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_X_FORWARDED_HOST    = True

# Send every plain-HTTP request to HTTPS in production. Safe and reversible:
# turn it off again and the next request is served over HTTP as before. Off in
# dev, where there is no certificate. Set SECURE_SSL_REDIRECT=False if the
# reverse proxy already terminates and redirects, to avoid a redirect loop.
SECURE_SSL_REDIRECT = (
    os.environ.get('SECURE_SSL_REDIRECT', 'True' if not DEBUG else 'False') == 'True'
)

# HSTS tells a browser to refuse plain HTTP for this domain for the given
# period, and the browser CACHES that instruction -- it cannot be withdrawn by
# changing the server. If the certificate lapses inside the window the site
# becomes unreachable, with no server-side remedy. So it is opt-in rather than
# on by default: set SECURE_HSTS_SECONDS once HTTPS is confirmed stable in
# production (31536000 is one year). `manage.py check --deploy` will warn until
# it is set, which is the intended prompt to make that decision deliberately.
SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '0'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = (
    os.environ.get('SECURE_HSTS_INCLUDE_SUBDOMAINS', 'True') == 'True'
)
SECURE_HSTS_PRELOAD = os.environ.get('SECURE_HSTS_PRELOAD', 'False') == 'True'


# ---------------------------------------------------------------------------
# Application definition
# ---------------------------------------------------------------------------

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # local apps
    'accounts.apps.AccountsConfig',
    'customers',
    'customer_vehicles',
    'sales',
    'billing',
    'rto',
    'service',
    'spares',
    'vas',
    'masters',
    'used_vehicles',
]

AUTH_USER_MODEL = 'accounts.User'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'accounts.middleware.RolePermissionMiddleware',
]

ROOT_URLCONF = 'ssbikez.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'accounts.context_processors.user_permissions',
                'accounts.context_processors.company_context',
                'accounts.context_processors.low_stock_alert',
            ],
        },
    },
]

WSGI_APPLICATION = 'ssbikez.wsgi.application'


# ---------------------------------------------------------------------------
# Database — dj-database-url supports DATABASE_URL env var for PostgreSQL
# ---------------------------------------------------------------------------

DATABASES = {
    'default': dj_database_url.config(
        default=f'sqlite:///db.sqlite3',
        conn_max_age=600,
        ssl_require=False,
    )
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ---------------------------------------------------------------------------
# Password hashing
#
# argon2-cffi has been a dependency since the security pass, but PASSWORD_HASHERS
# was never set -- so Django used its default order and every password was in
# fact hashed with PBKDF2. Argon2 won the Password Hashing Competition and is
# memory-hard, which PBKDF2 is not: it costs an attacker RAM per guess, not just
# CPU, and that is what makes large-scale offline cracking expensive.
#
# The rest of the list is kept, and kept in order, so that passwords hashed
# before this change still verify. Django re-hashes each one with Argon2 the
# next time its owner logs in, so the migration happens on its own.
# ---------------------------------------------------------------------------

PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.Argon2PasswordHasher',
    'django.contrib.auth.hashers.PBKDF2PasswordHasher',
    'django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher',
    'django.contrib.auth.hashers.ScryptPasswordHasher',
]

# ---------------------------------------------------------------------------
# Password validation
# ---------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# ---------------------------------------------------------------------------
# Internationalization
# ---------------------------------------------------------------------------

LANGUAGE_CODE = 'en-us'
TIME_ZONE     = 'Asia/Kolkata'
USE_I18N      = True
USE_TZ        = True


# ---------------------------------------------------------------------------
# Static & media files
# ---------------------------------------------------------------------------

STATIC_URL  = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']

# WhiteNoise serves static files efficiently in production
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'

MEDIA_URL   = '/media/'
MEDIA_ROOT  = BASE_DIR / 'media'


# ---------------------------------------------------------------------------
# Sessions & messages
# ---------------------------------------------------------------------------

SESSION_COOKIE_AGE              = 28800   # 8 hours
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
MESSAGE_STORAGE = 'django.contrib.messages.storage.session.SessionStorage'


# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------

if DEBUG:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
else:
    EMAIL_BACKEND = os.environ.get(
        'EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend'
    )
EMAIL_HOST          = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT          = int(os.environ.get('EMAIL_PORT', 587))
EMAIL_USE_TLS       = os.environ.get('EMAIL_USE_TLS', 'True') == 'True'
EMAIL_HOST_USER     = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL  = os.environ.get('DEFAULT_FROM_EMAIL', 'SSBikez ERP <noreply@ssbikez.com>')
EMAIL_TIMEOUT       = int(os.environ.get('EMAIL_TIMEOUT', 10))


# ---------------------------------------------------------------------------
# Auth redirects
# ---------------------------------------------------------------------------

LOGIN_URL           = '/accounts/login/'
LOGIN_REDIRECT_URL  = '/accounts/home/'
LOGOUT_REDIRECT_URL = '/accounts/login/'

# ---------------------------------------------------------------------------
# Logging — stream errors to stdout so Render captures them even when DEBUG=False
# ---------------------------------------------------------------------------

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'WARNING',
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'ERROR',
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console'],
            'level': 'ERROR',
            'propagate': False,
        },
    },
}
