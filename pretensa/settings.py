"""
Configuración del sistema web PRETENSA.

- Base de datos: SQLite por defecto (archivo db.sqlite3, sin instalar nada).
  Para PostgreSQL se define la variable de entorno DATABASE_URL, por ejemplo:
  DATABASE_URL=postgres://usuario:clave@localhost:5432/pretensa
- Las variables se leen del entorno o de un archivo .env en la raíz.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _cargar_env(ruta):
    """Lee un archivo .env sencillo (CLAVE=valor) sin dependencias externas."""
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        os.environ.setdefault(clave.strip(), valor.strip())


_cargar_env(BASE_DIR / ".env")

SECRET_KEY = os.environ.get(
    "SECRET_KEY", "clave-solo-para-desarrollo-cambiar-en-produccion-pretensa-2026"
)
DEBUG = os.environ.get("DEBUG", "True").lower() in ("1", "true", "si", "yes")
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "*").split(",")]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "apps.cuentas",
    "apps.catalogo",
    "apps.pedidos",
    "apps.produccion",
    "apps.inventario",
    "apps.optimizacion",
    "apps.reportes",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.cuentas.middleware.UsuarioActualMiddleware",
]

ROOT_URLCONF = "pretensa.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.cuentas.context_processors.menu",
            ],
        },
    },
]

WSGI_APPLICATION = "pretensa.wsgi.application"


def _base_de_datos():
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        try:
            import dj_database_url
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("Instale dj-database-url para usar DATABASE_URL") from exc
        return dj_database_url.parse(url, conn_max_age=600)
    return {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}


DATABASES = {"default": _base_de_datos()}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
]

LANGUAGE_CODE = "es-bo"
TIME_ZONE = "America/La_Paz"
USE_I18N = True
USE_TZ = True
USE_THOUSAND_SEPARATOR = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "cuentas:login"
LOGIN_REDIRECT_URL = "inicio"
LOGOUT_REDIRECT_URL = "cuentas:login"

MESSAGE_TAGS = {40: "danger"}
