from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("offices", views.OfficeViewSet, basename="office")
router.register("customers", views.CustomerViewSet, basename="customer")
router.register("dsl-services", views.DslServiceViewSet, basename="dsl-service")

urlpatterns = router.urls
