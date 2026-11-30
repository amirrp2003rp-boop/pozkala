from django.contrib import admin
from .models import Category,Product,Address,CartItem,Favorite,Order,OrderItem
admin.site.register([Category,Product,Address,CartItem,Favorite,Order,OrderItem])
