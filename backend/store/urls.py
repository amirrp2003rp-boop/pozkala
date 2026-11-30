from rest_framework.routers import DefaultRouter
from .views import CategoryViewSet,ProductViewSet,CartViewSet,AddressViewSet,OrderViewSet
router=DefaultRouter()
router.register("categories",CategoryViewSet)
router.register("products",ProductViewSet)
router.register("cart",CartViewSet,basename="cart")
router.register("addresses",AddressViewSet,basename="addresses")
router.register("orders",OrderViewSet,basename="orders")
urlpatterns=router.urls
