from django.db import models
from django.contrib.auth import get_user_model
User=get_user_model()
class Category(models.Model):
 name=models.CharField(max_length=120)
 slug=models.SlugField(unique=True)
 parent=models.ForeignKey("self",null=True,blank=True,on_delete=models.SET_NULL,related_name="children")
 is_active=models.BooleanField(default=True)
 def __str__(self): return self.name
class Product(models.Model):
 name=models.CharField(max_length=180)
 slug=models.SlugField(unique=True)
 description=models.TextField(blank=True)
 price=models.PositiveBigIntegerField()
 stock=models.PositiveIntegerField(default=0)
 image_url=models.URLField(blank=True)
 category=models.ForeignKey(Category,null=True,blank=True,on_delete=models.SET_NULL,related_name="products")
 is_active=models.BooleanField(default=True)
 created_at=models.DateTimeField(auto_now_add=True)
 updated_at=models.DateTimeField(auto_now=True)
 def __str__(self): return self.name
class Address(models.Model):
 user=models.ForeignKey(User,on_delete=models.CASCADE,related_name="addresses")
 title=models.CharField(max_length=80,blank=True)
 address_text=models.TextField()
 postal_code=models.CharField(max_length=20,blank=True)
 created_at=models.DateTimeField(auto_now_add=True)
class CartItem(models.Model):
 user=models.ForeignKey(User,on_delete=models.CASCADE,related_name="cart_items")
 product=models.ForeignKey(Product,on_delete=models.CASCADE)
 quantity=models.PositiveIntegerField(default=1)
 class Meta: unique_together=("user","product")
class Favorite(models.Model):
 user=models.ForeignKey(User,on_delete=models.CASCADE,related_name="favorites")
 product=models.ForeignKey(Product,on_delete=models.CASCADE)
 class Meta: unique_together=("user","product")
class Order(models.Model):
 STATUS=[("new","ثبت شده"),("processing","در حال آماده‌سازی"),("shipped","ارسال شده"),("delivered","تحویل"),("cancelled","لغو")]
 user=models.ForeignKey(User,on_delete=models.PROTECT,related_name="orders")
 total=models.PositiveBigIntegerField()
 status=models.CharField(max_length=20,choices=STATUS,default="new")
 created_at=models.DateTimeField(auto_now_add=True)
class OrderItem(models.Model):
 order=models.ForeignKey(Order,on_delete=models.CASCADE,related_name="items")
 product_name=models.CharField(max_length=180)
 unit_price=models.PositiveBigIntegerField()
 quantity=models.PositiveIntegerField()
