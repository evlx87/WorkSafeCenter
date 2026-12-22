from django.contrib.auth.views import LogoutView
from django.urls import path

from accounts.views import login_view
from .views_download import download_file

app_name = "accounts"

urlpatterns = [
    path("login/", login_view, name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("download/<str:model>/<int:pk>/", download_file, name="download_file"),
]
