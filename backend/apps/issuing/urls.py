from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("issues", views.IssueViewSet, basename="issue")

urlpatterns = [
    path("reports/activity/", views.ActivityReportView.as_view()),
    path("search/", views.SearchView.as_view()),
] + router.urls
