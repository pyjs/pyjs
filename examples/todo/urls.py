from django.conf import settings
from django.http import HttpResponse
from django.middleware.csrf import get_token
from django.urls import include, path
from django.views.static import serve
from pyjs.server.django import PyJSApplication

from .sync import TodoAPI
from .web import main

application = PyJSApplication(main, name="todo", body_attributes={"class": "bg-slate-50"})


def index(request):
    return application.response(request, main(), title="Tasks")


def csrf(request):
    return HttpResponse(get_token(request), content_type="text/plain")


urlpatterns = [
    path("", index),
    path("csrf/", csrf),
    path("api/", include(TodoAPI().urls)),
    path("static/todo/<path:path>", serve, {"document_root": settings.STATIC_ROOT}),
]
