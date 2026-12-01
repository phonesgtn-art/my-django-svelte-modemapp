from django.contrib import admin
from django.urls import include, path

from apps.core.views import spa_index

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.accounts.urls")),
    path("api/", include("apps.customers.urls")),
    path("api/", include("apps.inventory.urls")),
    path("api/", include("apps.issuing.urls")),
    path("api/", include("apps.statements.urls")),
    path("", spa_index),
]
