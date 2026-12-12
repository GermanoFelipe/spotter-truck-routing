from django.http import JsonResponse
from django.urls import path

from routing import views

urlpatterns = [
    path("api/routes", views.routes),
    path("api/assess", views.assess),
    path("api/health", lambda request: JsonResponse({"ok": True})),
]
