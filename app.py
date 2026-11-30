import os, secrets
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
app=Flask(__name__)
app.config['SECRET_KEY']=os.environ.get('SECRET_KEY') or secrets.token_hex(32)
uri=os.environ.get('DATABASE_URL','sqlite:///pozkala.db')
if uri.startswith('postgres://'): uri=uri.replace('postgres://','postgresql://',1)
app.config['SQLALCHEMY_DATABASE_URI']=uri; app.config['SQLALCHEMY_TRACK_MODIFICATIONS']=False
app.config['SESSION_COOKIE_HTTPONLY']=True; app.config['SESSION_COOKIE_SAMESITE']='Lax'; app.config['SESSION_COOKIE_SECURE']=os.getenv('COOKIE_SECURE','0')=='1'
db=SQLAlchemy(app); CSRFProtect(app); lm=LoginManager(app); lm.login_view='login'
class User(UserMixin,db.Model):
 id=db.Column(db.Integer,primary_key=True); email=db.Column(db.String(190),unique=True,nullable=False); name=db.Column(db.String(100),nullable=False); password=db.Column(db.String(255),nullable=False); is_admin=db.Column(db.Boolean,default=False)
class Product(db.Model):
 id=db.Column(db.Integer,primary_key=True); name=db.Column(db.String(180),nullable=False); slug=db.Column(db.String(190),unique=True,nullable=False); description=db.Column(db.Text,default=''); price=db.Column(db.Integer,nullable=False); stock=db.Column(db.Integer,default=0); image=db.Column(db.String(500),default=''); active=db.Column(db.Boolean,default=True)
class CartItem(db.Model):
 id=db.Column(db.Integer,primary_key=True); user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False); product_id=db.Column(db.Integer,db.ForeignKey('product.id'),nullable=False); qty=db.Column(db.Integer,default=1); product=db.relationship('Product')
class Order(db.Model):
 id=db.Column(db.Integer,primary_key=True); user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False); name=db.Column(db.String(100)); phone=db.Column(db.String(30)); address=db.Column(db.Text); status=db.Column(db.String(50),default='ثبت سفارش'); total=db.Column(db.Integer,nullable=False); created=db.Column(db.DateTime,default=datetime.utcnow); items=db.relationship('OrderLine',cascade='all,delete-orphan')
class OrderLine(db.Model):
 id=db.Column(db.Integer,primary_key=True); order_id=db.Column(db.Integer,db.ForeignKey('order.id')); product_name=db.Column(db.String(180)); price=db.Column(db.Integer); qty=db.Column(db.Integer)
@lm.user_loader
def load_user(uid): return db.session.get(User,int(uid))
@app.context_processor
def ctx(): return {'csrf_token':lambda:__import__('flask_wtf.csrf').csrf.generate_csrf(),'phone':os.getenv('STORE_PHONE','09935993018')}
def admin_check():
 if not current_user.is_authenticated or not current_user.is_admin: abort(403)
@app.route('/')
def home(): return render_template('home.html',products=Product.query.filter_by(active=True).all())
@app.route('/product/<slug>')
def product(slug): return render_template('product.html',p=Product.query.filter_by(slug=slug,active=True).first_or_404())
@app.route('/register',methods=['GET','POST'])
def register():
 if request.method=='POST':
  email=request.form.get('email','').strip().lower(); name=request.form.get('name','').strip(); pw=request.form.get('password','')
  if not email or not name or len(pw)<8: flash('اطلاعات نامعتبر؛ رمز باید حداقل ۸ کاراکتر باشد.'); return redirect(url_for('register'))
  if User.query.filter_by(email=email).first(): flash('این ایمیل قبلاً ثبت شده.'); return redirect(url_for('register'))
  u=User(email=email,name=name,password=generate_password_hash(pw));db.session.add(u);db.session.commit();login_user(u);return redirect(url_for('account'))
 return render_template('auth.html',mode='register')
@app.route('/login',methods=['GET','POST'])
def login():
 if request.method=='POST':
  u=User.query.filter_by(email=request.form.get('email','').strip().lower()).first()
  if u and check_password_hash(u.password,request.form.get('password','')): login_user(u);return redirect(url_for('admin') if u.is_admin else url_for('account'))
  flash('ایمیل یا رمز اشتباه است.')
 return render_template('auth.html',mode='login')
@app.route('/logout')
@login_required
def logout(): logout_user();return redirect(url_for('home'))
@app.route('/cart')
@login_required
def cart(): return render_template('cart.html',items=CartItem.query.filter_by(user_id=current_user.id).all())
@app.route('/cart/add/<int:pid>',methods=['POST'])
@login_required
def addcart(pid):
 p=db.session.get(Product,pid)
 if not p or not p.active or p.stock<1: flash('کالا در دسترس نیست.');return redirect(url_for('home'))
 i=CartItem.query.filter_by(user_id=current_user.id,product_id=pid).first()
 if i: i.qty=min(i.qty+1,p.stock)
 else: db.session.add(CartItem(user_id=current_user.id,product_id=pid,qty=1))
 db.session.commit();return redirect(url_for('cart'))
@app.route('/cart/remove/<int:itemid>',methods=['POST'])
@login_required
def removecart(itemid):
 i=CartItem.query.filter_by(id=itemid,user_id=current_user.id).first_or_404();db.session.delete(i);db.session.commit();return redirect(url_for('cart'))
@app.route('/checkout',methods=['GET','POST'])
@login_required
def checkout():
 items=CartItem.query.filter_by(user_id=current_user.id).all()
 if not items:return redirect(url_for('cart'))
 if request.method=='POST':
  name=request.form.get('name','').strip();phone=request.form.get('phone','').strip();address=request.form.get('address','').strip()
  if not name or not phone or len(address)<10:flash('اطلاعات ارسال را کامل کنید.');return redirect(url_for('checkout'))
  if any(x.qty>x.product.stock for x in items):flash('موجودی یکی از کالاها تغییر کرده.');return redirect(url_for('cart'))
  total=sum(x.product.price*x.qty for x in items);o=Order(user_id=current_user.id,name=name,phone=phone,address=address,total=total);db.session.add(o);db.session.flush()
  for x in items:o.items.append(OrderLine(product_name=x.product.name,price=x.product.price,qty=x.qty));x.product.stock-=x.qty;db.session.delete(x)
  db.session.commit();flash('سفارش ثبت شد؛ پرداخت با هماهنگی فروشنده انجام می‌شود.');return redirect(url_for('account'))
 return render_template('checkout.html',items=items,total=sum(x.product.price*x.qty for x in items))
@app.route('/account')
@login_required
def account():return render_template('account.html',orders=Order.query.filter_by(user_id=current_user.id).order_by(Order.created.desc()).all())
@app.route('/manage-panel')
@login_required
def admin():admin_check();return render_template('admin.html',products=Product.query.order_by(Product.id.desc()).all(),orders=Order.query.order_by(Order.created.desc()).all())
@app.route('/manage-panel/product',methods=['POST'])
@login_required
def save_product():
 admin_check();name=request.form.get('name','').strip();slug=request.form.get('slug','').strip();price=request.form.get('price','');stock=request.form.get('stock','')
 if not name or not slug or not price.isdigit() or not stock.isdigit():flash('اطلاعات نامعتبر.');return redirect(url_for('admin'))
 if Product.query.filter_by(slug=slug).first():flash('این شناسه URL قبلاً استفاده شده.');return redirect(url_for('admin'))
 db.session.add(Product(name=name,slug=slug,description=request.form.get('description',''),price=int(price),stock=int(stock),image=request.form.get('image','')));db.session.commit();return redirect(url_for('admin'))
@app.route('/manage-panel/product/delete/<int:pid>',methods=['POST'])
@login_required
def delete_product(pid):admin_check();p=db.session.get(Product,pid);p.active=False if p else True;db.session.commit();return redirect(url_for('admin'))
@app.route('/manage-panel/order/<int:oid>',methods=['POST'])
@login_required
def order_status(oid):admin_check();o=db.session.get(Order,oid);o.status=request.form.get('status','ثبت سفارش');db.session.commit();return redirect(url_for('admin'))
@app.route('/robots.txt')
def robots():return 'User-agent: *\nAllow: /\nDisallow: /manage-panel\nDisallow: /account\nDisallow: /cart\nDisallow: /checkout\nSitemap: '+request.url_root+'sitemap.xml\n',200,{'Content-Type':'text/plain'}
@app.route('/sitemap.xml')
def sitemap():
 pages=[request.url_root]+[request.url_root+'product/'+p.slug for p in Product.query.filter_by(active=True)]
 return '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<url><loc>'+u+'</loc></url>' for u in pages)+'</urlset>',200,{'Content-Type':'application/xml'}
with app.app_context():
 db.create_all()
 if not Product.query.first():db.session.add_all([Product(name='کارتخوان سیار اقتصادی',slug='portable-pos',description='کارتخوان قابل حمل مناسب کسب‌وکارهای روزمره.',price=3900000,stock=8),Product(name='کارتخوان اندرویدی',slug='android-pos',description='کارتخوان لمسی با امکانات پیشرفته.',price=7500000,stock=4),Product(name='کارتخوان رومیزی',slug='desktop-pos',description='مدل ثابت و جمع‌وجور.',price=3200000,stock=6)]);db.session.commit()
if __name__=='__main__':app.run()
