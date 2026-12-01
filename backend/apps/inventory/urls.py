from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("modems", views.ModemViewSet, basename="modem")
router.register("movements", views.MovementViewSet, basename="movement")

urlpatterns = [path("stock/summary/", views.StockSummaryView.as_view())] + router.urls
