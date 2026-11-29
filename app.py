import os,sqlite3,secrets
from functools import wraps
from flask import Flask,render_template,request,redirect,url_for,session,flash,abort
from werkzeug.security import generate_password_hash,check_password_hash
app=Flask(__name__); app.secret_key=os.environ.get("SECRET_KEY") or secrets.token_hex(32); DB=os.environ.get("DATABASE_PATH","pozkala.db")
def db():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
def init():
 c=db(); c.executescript("""
 CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,username TEXT UNIQUE,password TEXT,role TEXT DEFAULT 'customer',seller_status TEXT DEFAULT 'none');
 CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,seller_id INTEGER,title TEXT,description TEXT,price INTEGER,stock INTEGER,image TEXT,category TEXT,approved INTEGER DEFAULT 0);
 CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY,user_id INTEGER,total INTEGER,status TEXT DEFAULT 'ثبت شده',created_at TEXT DEFAULT CURRENT_TIMESTAMP);
 CREATE TABLE IF NOT EXISTS order_items(id INTEGER PRIMARY KEY,order_id INTEGER,product_id INTEGER,title TEXT,price INTEGER,quantity INTEGER,seller_id INTEGER);
 """); c.commit(); c.close()
def user():
 if 'uid' not in session:return None
 c=db(); u=c.execute("SELECT * FROM users WHERE id=?",(session['uid'],)).fetchone(); c.close(); return u
def need(f):
 @wraps(f)
 def w(*a,**k):
  if not user(): flash("ابتدا وارد حساب شوید."); return redirect(url_for('login'))
  return f(*a,**k)
 return w
def role(r):
 def deco(f):
  @wraps(f)
  def w(*a,**k):
   u=user()
   if not u or u['role']!=r:abort(403)
   return f(*a,**k)
  return w
 return deco
@app.context_processor
def common(): return {'user':user(),'cart_count':sum(session.get('cart',{}).values())}
@app.route('/')
def home():
 q=request.args.get('q',''); c=db(); p=c.execute("SELECT * FROM products WHERE approved=1 AND (title LIKE ? OR category LIKE ?) ORDER BY id DESC",('%'+q+'%','%'+q+'%')).fetchall(); c.close(); return render_template('home.html',products=p,q=q)
@app.route('/product/<int:id>')
def product(id):
 c=db(); p=c.execute("SELECT * FROM products WHERE id=? AND approved=1",(id,)).fetchone(); c.close()
 if not p:abort(404)
 return render_template('product.html',p=p)
@app.route('/register',methods=['GET','POST'])
def register():
 if request.method=='POST':
  un=request.form.get('username','').strip(); pw=request.form.get('password','')
  if len(un)<3 or len(pw)<8:flash("نام کاربری حداقل ۳ و رمز حداقل ۸ کاراکتر باشد.")
  else:
   c=db()
   try:c.execute("INSERT INTO users(username,password) VALUES(?,?)",(un,generate_password_hash(pw)));c.commit();flash("حساب ساخته شد.");return redirect('/login')
   except sqlite3.IntegrityError:flash("نام کاربری تکراری است.")
   finally:c.close()
 return render_template('auth.html',mode='register')
@app.route('/login',methods=['GET','POST'])
def login():
 if request.method=='POST':
  c=db(); u=c.execute("SELECT * FROM users WHERE username=?",(request.form.get('username',''),)).fetchone();c.close()
  if u and check_password_hash(u['password'],request.form.get('password','')):
   session.clear();session['uid']=u['id'];return redirect('/dashboard')
  flash("ورود ناموفق.")
 return render_template('auth.html',mode='login')
@app.route('/logout')
def logout():session.clear();return redirect('/')
@app.route('/dashboard')
@need
def dashboard():
 u=user()
 if u['role']=='admin':return redirect('/admin')
 if u['role']=='seller':return redirect('/seller')
 c=db(); orders=c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC",(u['id'],)).fetchall();c.close();return render_template('account.html',orders=orders)
@app.route('/seller/request',methods=['POST'])
@need
def request_seller():
 flash("فروشندگی در پوزکالا فقط برای مالک سایت فعال است.")
 return redirect('/dashboard')
@app.route('/cart')
def cart():
 c=db();items=[];total=0
 for pid,q in session.get('cart',{}).items():
  p=c.execute("SELECT * FROM products WHERE id=? AND approved=1",(int(pid),)).fetchone()
  if p:items.append((p,q,p['price']*q));total+=p['price']*q
 c.close();return render_template('cart.html',items=items,total=total)
@app.route('/cart/add/<int:id>',methods=['POST'])
def add(id):
 c=db();p=c.execute("SELECT * FROM products WHERE id=? AND approved=1",(id,)).fetchone();c.close()
 if not p:abort(404)
 cart=session.get('cart',{});cart[str(id)]=min(cart.get(str(id),0)+1,max(p['stock'],1));session['cart']=cart;flash("به سبد اضافه شد.");return redirect(request.referrer or '/')
@app.route('/cart/update',methods=['POST'])
def update():
 cart=session.get('cart',{})
 for k,v in request.form.items():
  try:q=int(v)
  except:q=0
  if q<=0:cart.pop(k,None)
  elif k.isdigit():cart[k]=min(q,99)
 session['cart']=cart;return redirect('/cart')
@app.route('/checkout',methods=['POST'])
@need
def checkout():
 c=db(); items=[]; total=0
 for pid,q in session.get('cart',{}).items():
  p=c.execute("SELECT * FROM products WHERE id=? AND approved=1",(int(pid),)).fetchone()
  if p and p['stock']>=q:items.append((p,q));total+=p['price']*q
 if not items:c.close();flash("محصولات در دسترس نیستند.");return redirect('/cart')
 oid=c.execute("INSERT INTO orders(user_id,total) VALUES(?,?)",(session['uid'],total)).lastrowid
 for p,q in items:
  c.execute("INSERT INTO order_items(order_id,product_id,title,price,quantity,seller_id) VALUES(?,?,?,?,?,?)",(oid,p['id'],p['title'],p['price'],q,p['seller_id']));c.execute("UPDATE products SET stock=stock-? WHERE id=?",(q,p['id']))
 c.commit();c.close();session['cart']={};flash("سفارش آزمایشی ثبت شد؛ پرداخت واقعی فعال نیست.");return redirect('/dashboard')
@app.route('/seller')
@need
def seller():
 u=user()
 if u['role']!='admin': abort(403)
 u=user();c=db();products=c.execute("SELECT * FROM products WHERE seller_id=?",(u['id'],)).fetchall();orders=c.execute("SELECT oi.*,o.status,o.id AS orderid FROM order_items oi JOIN orders o ON o.id=oi.order_id WHERE oi.seller_id=? ORDER BY o.id DESC",(u['id'],)).fetchall();c.close();return render_template('seller.html',products=products,orders=orders)
@app.route('/seller/product',methods=['POST'])
@need
def add_product():
 u=user()
 if u['role']!='admin': abort(403)
 try:price=int(request.form['price']);stock=int(request.form['stock'])
 except:price=0;stock=-1
 title=request.form.get('title','').strip()
 if not title or price<=0 or stock<0:flash("اطلاعات نامعتبر");return redirect('/seller')
 c=db();c.execute("INSERT INTO products(seller_id,title,description,price,stock,image,category) VALUES(?,?,?,?,?,?,?)",(u['id'],title,request.form.get('description',''),price,stock,request.form.get('image',''),request.form.get('category','عمومی')));c.execute("UPDATE products SET approved=1 WHERE seller_id=? AND title=?",(u['id'],title));c.commit();c.close();flash("محصول ثبت و در فروشگاه نمایش داده شد.");return redirect('/seller')
@app.route('/seller/delete/<int:id>',methods=['POST'])
@need
def del_product(id):
 if user()['role']!='admin': abort(403)
 c=db();c.execute("DELETE FROM products WHERE id=? AND seller_id=?",(id,user()['id']));c.commit();c.close();return redirect('/seller')
@app.route('/admin')
@role('admin')
def admin():
 c=db();users=c.execute("SELECT * FROM users ORDER BY id DESC").fetchall();products=c.execute("SELECT p.*,u.username AS sellername FROM products p LEFT JOIN users u ON u.id=p.seller_id ORDER BY p.id DESC").fetchall();orders=c.execute("SELECT o.*,u.username FROM orders o JOIN users u ON u.id=o.user_id ORDER BY o.id DESC").fetchall();c.close();return render_template('admin.html',users=users,products=products,orders=orders)
@app.route('/admin/seller/<int:id>/<action>',methods=['POST'])
@role('admin')
def admin_seller(id,action):
 c=db()
 if action=='reject':c.execute("UPDATE users SET seller_status='rejected',role='customer' WHERE id=?",(id,))
 elif action=='approve':abort(403)
 else:abort(400)
 c.commit();c.close();return redirect('/admin')
@app.route('/admin/product/<int:id>/<action>',methods=['POST'])
@role('admin')
def admin_product(id,action):
 c=db()
 if action=='approve':c.execute("UPDATE products SET approved=1 WHERE id=?",(id,))
 elif action=='hide':c.execute("UPDATE products SET approved=0 WHERE id=?",(id,))
 elif action=='delete':c.execute("DELETE FROM products WHERE id=?",(id,))
 else:abort(400)
 c.commit();c.close();return redirect('/admin')
@app.route('/admin/order/<int:id>/<status>',methods=['POST'])
@role('admin')
def admin_order(id,status):
 if status not in ['ثبت شده','در حال پردازش','ارسال شده','تحویل شده','لغو شده']:abort(400)
 c=db();c.execute("UPDATE orders SET status=? WHERE id=?",(status,id));c.commit();c.close();return redirect('/admin')
@app.errorhandler(403)
def e403(e):return render_template('error.html',message="دسترسی ندارید"),403
@app.errorhandler(404)
def e404(e):return render_template('error.html',message="یافت نشد"),404
def seed():
 un=os.environ.get('ADMIN_USERNAME');pw=os.environ.get('ADMIN_PASSWORD')
 if un and pw:
  c=db()
  if not c.execute("SELECT id FROM users WHERE username=?",(un,)).fetchone():c.execute("INSERT INTO users(username,password,role) VALUES(?,?, 'admin')",(un,generate_password_hash(pw)))
  c.commit();c.close()
init();seed()
if __name__=='__main__':app.run(host='0.0.0.0',port=int(os.environ.get('PORT',5000)))
