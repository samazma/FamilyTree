from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from config.admin_site import LocalLoginForm
from . import views

app_name = "local"

urlpatterns = [
    path("login/", LoginView.as_view(
        template_name="local/login.html", authentication_form=LocalLoginForm,
        next_page="/",
    ), name="login"),
    path("logout/", LogoutView.as_view(next_page="local:login"), name="logout"),
    path("", views.people, name="people"),
    path("families/", views.families, name="families"),
    path("marriages/", views.marriages, name="marriages"),
    path("lookup/", views.lookup, name="lookup"),
    path("preview/", views.preview, name="preview"),
    path("families/<int:pk>/visibility/", views.visibility, name="visibility"),
]
for section in ("people", "families", "marriages"):
    urlpatterns += [
        path(f"{section}/add/", views.edit, {"section": section}, name=section + "_add"),
        path(f"{section}/<int:pk>/", views.edit, {"section": section}, name=section + "_edit"),
    ]
