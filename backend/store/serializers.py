from rest_framework import serializers
from .models import Category,Product,CartItem,Address,Order,OrderItem
class CategorySerializer(serializers.ModelSerializer):
 class Meta: model=Category; fields=["id","name","slug","parent","is_active"]
class ProductSerializer(serializers.ModelSerializer):
 class Meta: model=Product; fields=["id","name","slug","description","price","stock","image_url","category","is_active","created_at"]
class CartItemSerializer(serializers.ModelSerializer):
 product=ProductSerializer(read_only=True)
 class Meta: model=CartItem; fields=["id","product","quantity"]
class AddressSerializer(serializers.ModelSerializer):
 class Meta: model=Address; fields=["id","title","address_text","postal_code"]
class OrderItemSerializer(serializers.ModelSerializer):
 class Meta: model=OrderItem; fields=["product_name","unit_price","quantity"]
class OrderSerializer(serializers.ModelSerializer):
 items=OrderItemSerializer(many=True,read_only=True)
 class Meta: model=Order; fields=["id","total","status","created_at","items"]
