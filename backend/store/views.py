from rest_framework import viewsets,filters
from rest_framework.permissions import AllowAny,IsAuthenticated
from .models import Category,Product,CartItem,Address,Order
from .serializers import CategorySerializer,ProductSerializer,CartItemSerializer,AddressSerializer,OrderSerializer
class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
 queryset=Category.objects.filter(is_active=True); serializer_class=CategorySerializer; permission_classes=[AllowAny]
class ProductViewSet(viewsets.ReadOnlyModelViewSet):
 queryset=Product.objects.filter(is_active=True).select_related("category"); serializer_class=ProductSerializer; permission_classes=[AllowAny]; lookup_field="slug"; filter_backends=[filters.SearchFilter,filters.OrderingFilter]; search_fields=["name","description"]; ordering_fields=["price","created_at"]
class CartViewSet(viewsets.ModelViewSet):
 serializer_class=CartItemSerializer; permission_classes=[IsAuthenticated]
 def get_queryset(self): return CartItem.objects.filter(user=self.request.user).select_related("product")
 def perform_create(self,serializer): serializer.save(user=self.request.user)
class AddressViewSet(viewsets.ModelViewSet):
 serializer_class=AddressSerializer; permission_classes=[IsAuthenticated]
 def get_queryset(self): return Address.objects.filter(user=self.request.user)
 def perform_create(self,serializer): serializer.save(user=self.request.user)
class OrderViewSet(viewsets.ReadOnlyModelViewSet):
 serializer_class=OrderSerializer; permission_classes=[IsAuthenticated]
 def get_queryset(self): return Order.objects.filter(user=self.request.user).prefetch_related("items")
