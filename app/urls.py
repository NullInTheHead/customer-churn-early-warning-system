from django.conf import settings
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from cases import views

urlpatterns = [
    path("", views.dashboard, name="queue"),
    path("healthz/", views.health, name="health"),
    path("method/", views.methodology, name="method"),
    path("queue.csv", views.export, name="export"),
    path("visitors/<slug:reference>/", views.detail, name="detail"),
    path("visitors/<slug:reference>/review/", views.decide, name="decide"),
]
if not settings.DEMO:
    urlpatterns += [
        path("login/", LoginView.as_view(template_name="cases/login.html"), name="login"),
        path("logout/", LogoutView.as_view(), name="logout"),
    ]
