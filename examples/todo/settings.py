import os
import secrets

SECRET_KEY = secrets.token_hex(32)
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "10.0.2.2"]
ROOT_URLCONF = "pyjs_examples.todo.urls"
INSTALLED_APPS = ["pyjs_examples.todo"]
MIDDLEWARE = ["django.middleware.csrf.CsrfViewMiddleware"]
CSRF_FAILURE_VIEW = "pyjs.server.django.csrf_failure"
STATIC_URL = "/static/"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("PYJS_TODO_DB", "build/todo/tasks.sqlite3"),
        "OPTIONS": {"transaction_mode": "IMMEDIATE"},
    }
}
