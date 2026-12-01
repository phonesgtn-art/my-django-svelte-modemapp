from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("statements", views.StatementViewSet, basename="statement")

urlpatterns = [
    path("statements/uncosted/", views.UncostedView.as_view()),
    path("statements/set-cost/", views.SetCostView.as_view()),
] + router.urls
