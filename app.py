import os, sqlite3, secrets
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

app=Flask(__name__)
app.secret_key=os.environ.get('SECRET_KEY') or secrets.token_hex(32)
DB=os.environ.get('DATABASE_PATH','pozkala.db')
ADMIN_USER=os.environ.get('ADMIN_USERNAME','admin')
ADMIN_HASH=os.environ.get('ADMIN_PASSWORD_HASH')

def db():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c

def init_db():
 c=db(); c.executescript('''
 CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, password_hash TEXT);
 CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT, description TEXT, price INTEGER, stock INTEGER, category TEXT, image TEXT DEFAULT '', active INTEGER DEFAULT 1);
 CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, user_id INTEGER, total INTEGER, status TEXT DEFAULT 'ثبت شده', created TEXT DEFAULT CURRENT_TIMESTAMP);
 CREATE TABLE IF NOT EXISTS order_items(id INTEGER PRIMARY KEY, order_id INTEGER, product_id INTEGER, name TEXT, price INTEGER, qty INTEGER);
 ''')
 if not c.execute('SELECT count(*) FROM products').fetchone()[0]:
  seed=[('کارت‌خوان سیار مدل A','دستگاه کارت‌خوان سیار با نمایشگر و باتری',4500000,12,'کارت‌خوان سیار',''),('کارت‌خوان رومیزی مدل B','کارت‌خوان مناسب فروشگاه',3200000,8,'کارت‌خوان رومیزی',''),('کارت‌خوان اندرویدی مدل C','کارت‌خوان با صفحه لمسی',7200000,5,'اندرویدی',''),('پایه کارت‌خوان','پایه نگهدارنده دستگاه',450000,20,'لوازم جانبی','')]
  c.executemany('INSERT INTO products(name,description,price,stock,category,image) VALUES(?,?,?,?,?,?)',seed)
 c.commit(); c.close()
init_db()

def admin_required(f):
 @wraps(f)
 def w(*a,**kw):
  if not session.get('admin'): return redirect(url_for('admin_login'))
  return f(*a,**kw)
 return w

def customer_required(f):
 @wraps(f)
 def w(*a,**kw):
  if not session.get('uid'): return redirect(url_for('login'))
  return f(*a,**kw)
 return w

@app.route('/')
def home():
 q=request.args.get('q','').strip(); c=db()
 if q: products=c.execute('SELECT * FROM products WHERE active=1 AND (name LIKE ? OR category LIKE ?) ORDER BY id DESC',('%'+q+'%','%'+q+'%')).fetchall()
 else: products=c.execute('SELECT * FROM products WHERE active=1 ORDER BY id DESC').fetchall()
 c.close(); return render_template('home.html',products=products,q=q)

@app.route('/product/<int:pid>')
def product(pid):
 c=db(); p=c.execute('SELECT * FROM products WHERE id=? AND active=1',(pid,)).fetchone(); c.close()
 if not p: return redirect(url_for('home'))
 return render_template('product.html',p=p)

@app.route('/cart')
def cart():
 ids=session.get('cart',{}); c=db(); items=[]; total=0
 for k,v in ids.items():
  p=c.execute('SELECT * FROM products WHERE id=? AND active=1',(int(k),)).fetchone()
  if p and int(v)>0: items.append({'p':p,'qty':int(v),'subtotal':p['price']*int(v)}); total+=p['price']*int(v)
 c.close(); return render_template('cart.html',items=items,total=total)

@app.route('/cart/add/<int:pid>',methods=['POST'])
def add_cart(pid):
 c=db(); p=c.execute('SELECT * FROM products WHERE id=? AND active=1',(pid,)).fetchone(); c.close()
 if p and p['stock']>0:
  cart=session.get('cart',{}); cart[str(pid)]=min(int(cart.get(str(pid),0))+1,p['stock']); session['cart']=cart; flash('محصول به سبد اضافه شد.')
 return redirect(request.referrer or url_for('home'))
@app.route('/cart/remove/<int:pid>',methods=['POST'])
def remove_cart(pid):
 cart=session.get('cart',{}); cart.pop(str(pid),None); session['cart']=cart; return redirect(url_for('cart'))

@app.route('/register',methods=['GET','POST'])
def register():
 if request.method=='POST':
  u=request.form.get('username','').strip(); pw=request.form.get('password','')
  if len(u)<3 or len(pw)<8: flash('نام کاربری حداقل ۳ و رمز حداقل ۸ کاراکتر باشد.')
  else:
   c=db()
   try: c.execute('INSERT INTO users(username,password_hash) VALUES(?,?)',(u,generate_password_hash(pw))); c.commit(); flash('ثبت‌نام انجام شد؛ وارد شوید.'); return redirect(url_for('login'))
   except sqlite3.IntegrityError: flash('این نام کاربری قبلاً ثبت شده است.')
   finally: c.close()
 return render_template('auth.html',mode='register')
@app.route('/login',methods=['GET','POST'])
def login():
 if request.method=='POST':
  c=db(); u=c.execute('SELECT * FROM users WHERE username=?',(request.form.get('username','').strip(),)).fetchone(); c.close()
  if u and check_password_hash(u['password_hash'],request.form.get('password','')): session['uid']=u['id']; session['username']=u['username']; return redirect(url_for('account'))
  flash('نام کاربری یا رمز نادرست است.')
 return render_template('auth.html',mode='login')
@app.route('/logout')
def logout(): session.clear(); return redirect(url_for('home'))
@app.route('/account')
@customer_required
def account():
 c=db(); orders=c.execute('SELECT * FROM orders WHERE user_id=? ORDER BY id DESC',(session['uid'],)).fetchall(); c.close(); return render_template('account.html',orders=orders)
@app.route('/checkout',methods=['POST'])
@customer_required
def checkout():
 cart=session.get('cart',{}); c=db(); items=[]; total=0
 for k,v in cart.items():
  p=c.execute('SELECT * FROM products WHERE id=? AND active=1',(int(k),)).fetchone(); qty=int(v)
  if p and qty>0 and p['stock']>=qty: items.append((p,qty)); total+=p['price']*qty
 if not items: c.close(); flash('سبد خالی یا موجودی ناکافی است.'); return redirect(url_for('cart'))
 cur=c.execute('INSERT INTO orders(user_id,total) VALUES(?,?)',(session['uid'],total)); oid=cur.lastrowid
 for p,qty in items:
  c.execute('INSERT INTO order_items(order_id,product_id,name,price,qty) VALUES(?,?,?,?,?)',(oid,p['id'],p['name'],p['price'],qty)); c.execute('UPDATE products SET stock=stock-? WHERE id=?',(qty,p['id']))
 c.commit(); c.close(); session['cart']={}; flash('سفارش آزمایشی شما ثبت شد.'); return redirect(url_for('account'))

@app.route('/admin',methods=['GET','POST'])
def admin_login():
 if session.get('admin'): return redirect(url_for('dashboard'))
 if request.method=='POST':
  pw=request.form.get('password',''); user=request.form.get('username','')
  valid=(user==ADMIN_USER and ((ADMIN_HASH and check_password_hash(ADMIN_HASH,pw)) or (not ADMIN_HASH and pw==os.environ.get('ADMIN_PASSWORD',''))))
  if valid and pw: session['admin']=True; return redirect(url_for('dashboard'))
  flash('ورود مدیر ناموفق بود. تنظیمات محیط Render را بررسی کن.')
 return render_template('admin_login.html')
@app.route('/admin/logout')
def admin_logout(): session.pop('admin',None); return redirect(url_for('admin_login'))
@app.route('/admin/dashboard')
@admin_required
def dashboard():
 c=db(); products=c.execute('SELECT * FROM products ORDER BY id DESC').fetchall(); orders=c.execute('SELECT o.*,u.username FROM orders o JOIN users u ON u.id=o.user_id ORDER BY o.id DESC').fetchall(); stats={'products':len(products),'orders':len(orders),'sales':sum(x['total'] for x in orders)}; c.close(); return render_template('dashboard.html',products=products,orders=orders,stats=stats)
@app.route('/admin/product',methods=['POST'])
@admin_required
def save_product():
 try: name=request.form['name'].strip(); price=int(request.form['price']); stock=int(request.form['stock']); desc=request.form.get('description',''); cat=request.form.get('category',''); image=request.form.get('image',''); pid=request.form.get('id')
 except: flash('اطلاعات محصول نامعتبر است.'); return redirect(url_for('dashboard'))
 if not name or price<0 or stock<0: flash('نام، قیمت یا موجودی نامعتبر است.'); return redirect(url_for('dashboard'))
 c=db()
 if pid: c.execute('UPDATE products SET name=?,description=?,price=?,stock=?,category=?,image=? WHERE id=?',(name,desc,price,stock,cat,image,pid))
 else: c.execute('INSERT INTO products(name,description,price,stock,category,image) VALUES(?,?,?,?,?,?)',(name,desc,price,stock,cat,image))
 c.commit(); c.close(); flash('محصول ذخیره شد.'); return redirect(url_for('dashboard'))
@app.route('/admin/product/delete/<int:pid>',methods=['POST'])
@admin_required
def delete_product(pid):
 c=db(); c.execute('UPDATE products SET active=0 WHERE id=?',(pid,)); c.commit(); c.close(); return redirect(url_for('dashboard'))
@app.route('/admin/order/<int:oid>',methods=['POST'])
@admin_required
def order_status(oid):
 s=request.form.get('status','ثبت شده'); allowed=['ثبت شده','در حال آماده‌سازی','ارسال شده','تحویل شده','لغو شده']
 if s in allowed:
  c=db(); c.execute('UPDATE orders SET status=? WHERE id=?',(s,oid)); c.commit(); c.close()
 return redirect(url_for('dashboard'))
@app.route('/admin/order/<int:oid>/details')
@admin_required
def order_details(oid):
 c=db(); items=c.execute('SELECT * FROM order_items WHERE order_id=?',(oid,)).fetchall(); c.close(); return render_template('order_details.html',items=items,oid=oid)
if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.environ.get('PORT',5000)))
