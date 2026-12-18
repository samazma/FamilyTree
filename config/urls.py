from django.contrib import admin
from django.contrib.staticfiles.views import serve
from django.urls import include, path

urlpatterns = [
    path("", include("genealogy.urls")),
    path("admin/", admin.site.urls),
    # Serve the bundled administration assets locally with debug pages disabled.
    path("static/<path:path>", serve, {"insecure": True}),
]
