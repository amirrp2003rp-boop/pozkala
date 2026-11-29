import os, sqlite3, secrets, hmac, hashlib
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.environ.get('HTTPS_ONLY','0')=='1')
DB = os.environ.get('DATABASE_PATH','pozkala.db')
ADMIN_USER=os.environ.get('ADMIN_USERNAME','admin')
ADMIN_HASH=os.environ.get('ADMIN_PASSWORD_HASH')
ADMIN_PASSWORD=os.environ.get('ADMIN_PASSWORD')

def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA journal_mode=WAL'); return c

def init():
    c=db(); c.executescript('''CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT DEFAULT '', price INTEGER NOT NULL, stock INTEGER NOT NULL DEFAULT 0, image TEXT DEFAULT '', category TEXT DEFAULT 'عمومی');
    CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, customer TEXT NOT NULL, address TEXT NOT NULL, total INTEGER NOT NULL, status TEXT NOT NULL, payment_status TEXT NOT NULL, payment_ref TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS order_items(id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id), product_id INTEGER, name TEXT, price INTEGER, qty INTEGER);
    CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, phone TEXT DEFAULT '', created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS addresses(id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id) ON DELETE CASCADE, title TEXT DEFAULT 'خانه', recipient TEXT NOT NULL, phone TEXT DEFAULT '', address TEXT NOT NULL, postal_code TEXT DEFAULT '');
    ''')
    # Add customer ownership to orders for account history (migration-safe)
    cols=[r['name'] for r in c.execute('PRAGMA table_info(orders)').fetchall()]
    if 'customer_id' not in cols: c.execute('ALTER TABLE orders ADD COLUMN customer_id INTEGER REFERENCES customers(id)')
    if c.execute('select count(*) from products').fetchone()[0]==0:
        c.executemany('insert into products(name,description,price,stock,image,category) values(?,?,?,?,?,?)',[(n,d,p,s,i,cat) for n,d,p,s,i,cat in [ ('گجت هوشمند','محصول نمونه برای شروع فروشگاه',1290000,8,'','گجت'),('هدفون بی‌سیم','صدای شفاف و طراحی سبک',890000,12,'','لوازم جانبی'),('ساعت هوشمند','نمایش اعلان‌ها و پایش فعالیت',2190000,5,'','گجت')]])
    c.commit(); c.close()
init()

def csrf():
    if 'csrf' not in session: session['csrf']=secrets.token_urlsafe(24)
    return session['csrf']
@app.context_processor
def inject(): return {'csrf_token':csrf, 'admin_logged':session.get('admin_logged',False), 'customer_logged':session.get('customer_id'), 'customer_name':session.get('customer_name')}
@app.before_request
def check_csrf():
    if request.method=='POST':
        token=request.form.get('csrf')
        if not token or not hmac.compare_digest(token,session.get('csrf','')): abort(400)

def products():
    c=db(); rows=c.execute('select * from products order by id desc').fetchall(); c.close(); return rows
@app.route('/')
def home():
    q=request.args.get('q','').strip(); c=db()
    if q: rows=c.execute('select * from products where name like ? or category like ?',('%'+q+'%','%'+q+'%')).fetchall()
    else: rows=c.execute('select * from products order by id desc').fetchall()
    c.close(); return render_template('home.html',products=rows,q=q)
@app.route('/product/<int:pid>')
def product(pid):
    c=db(); p=c.execute('select * from products where id=?',(pid,)).fetchone(); c.close()
    if not p: abort(404)
    return render_template('product.html',p=p)
@app.route('/cart/add/<int:pid>',methods=['POST'])
def add(pid):
    c=db(); p=c.execute('select stock from products where id=?',(pid,)).fetchone(); c.close()
    if not p: abort(404)
    cart=session.setdefault('cart',{}); k=str(pid); cart[k]=min(int(cart.get(k,0))+1, int(p['stock'])); session['cart']=cart
    flash('محصول به سبد اضافه شد.'); return redirect(url_for('home'))
@app.route('/cart/remove/<int:pid>',methods=['POST'])
def remove(pid):
    cart=session.get('cart',{}); cart.pop(str(pid),None); session['cart']=cart; return redirect(url_for('cart'))
@app.route('/cart')
def cart():
    c=db(); items=[]; total=0
    for k,q in session.get('cart',{}).items():
        p=c.execute('select * from products where id=?',(int(k),)).fetchone()
        if p: items.append({'p':p,'q':q,'subtotal':p['price']*q}); total+=p['price']*q
    c.close(); return render_template('cart.html',items=items,total=total)
@app.route('/checkout',methods=['GET','POST'])
def checkout():
    cart=session.get('cart',{})
    if not cart: return redirect(url_for('cart'))
    if request.method=='POST':
        customer=request.form.get('customer','').strip(); address=request.form.get('address','').strip()
        if session.get('customer_id') and not customer: customer=session.get('customer_name','')
        if not customer or not address: flash('نام و نشانی را وارد کنید.'); return redirect(url_for('checkout'))
        c=db(); items=[]; total=0
        for k,q in cart.items():
            p=c.execute('select * from products where id=?',(int(k),)).fetchone()
            if not p or q<1 or q>p['stock']: c.close(); flash('موجودی محصول تغییر کرده؛ سبد را بررسی کنید.'); return redirect(url_for('cart'))
            items.append((p,q)); total+=p['price']*q
        cur=c.execute('insert into orders(customer,address,total,status,payment_status,customer_id) values(?,?,?,?,?,?)',(customer,address,total,'در انتظار پرداخت','پرداخت نشده',session.get('customer_id'))); oid=cur.lastrowid
        for p,q in items: c.execute('insert into order_items(order_id,product_id,name,price,qty) values(?,?,?,?,?)',(oid,p['id'],p['name'],p['price'],q))
        c.commit(); c.close(); session['cart']={}; session['pending_order']=oid
        return redirect(url_for('sandbox_payment',oid=oid))
    c=db(); saved=c.execute('select * from addresses where customer_id=?',(session['customer_id'],)).fetchall() if session.get('customer_id') else []; u=c.execute('select * from customers where id=?',(session['customer_id'],)).fetchone() if session.get('customer_id') else None; c.close(); return render_template('checkout.html',saved=saved,u=u)
@app.route('/sandbox/payment/<int:oid>',methods=['GET','POST'])
def sandbox_payment(oid):
    c=db(); order=c.execute('select * from orders where id=?',(oid,)).fetchone(); c.close()
    if not order: abort(404)
    if order['payment_status']=='پرداخت شده': return redirect(url_for('receipt',oid=oid))
    if request.method=='POST':
        outcome=request.form.get('outcome')
        if outcome=='success':
            c=db(); o=c.execute('select * from orders where id=?',(oid,)).fetchone()
            if o and o['payment_status']!='پرداخت شده':
                c.execute("update orders set payment_status='پرداخت شده',status='ثبت سفارش',payment_ref=? where id=?",('SANDBOX-'+secrets.token_hex(6),oid))
                for it in c.execute('select product_id,qty from order_items where order_id=?',(oid,)).fetchall(): c.execute('update products set stock=max(0,stock-?) where id=?',(it['qty'],it['product_id']))
                c.commit()
            c.close(); return redirect(url_for('receipt',oid=oid))
        flash('پرداخت آزمایشی لغو شد؛ سفارش در حالت پرداخت‌نشده باقی ماند.'); return redirect(url_for('receipt',oid=oid))
    return render_template('sandbox.html',order=order)
@app.route('/receipt/<int:oid>')
def receipt(oid):
    c=db(); o=c.execute('select * from orders where id=?',(oid,)).fetchone(); items=c.execute('select * from order_items where order_id=?',(oid,)).fetchall() if o else []; c.close()
    if not o: abort(404)
    return render_template('receipt.html',o=o,items=items)
@app.route('/register',methods=['GET','POST'])
def register():
    if request.method=='POST':
        name=request.form.get('name','').strip(); email=request.form.get('email','').strip().lower(); password=request.form.get('password',''); phone=request.form.get('phone','').strip()
        if not name or not email or len(password)<8: flash('نام و ایمیل لازم است و رمز باید حداقل ۸ کاراکتر باشد.')
        else:
            c=db()
            try:
                cur=c.execute('insert into customers(name,email,password_hash,phone) values(?,?,?,?)',(name,email,generate_password_hash(password),phone)); c.commit(); session['customer_id']=cur.lastrowid; session['customer_name']=name; flash('حساب کاربری ساخته شد.')
                c.close(); return redirect(url_for('account'))
            except sqlite3.IntegrityError: c.close(); flash('این ایمیل قبلاً ثبت شده است.')
    return render_template('register.html')
@app.route('/login',methods=['GET','POST'])
def customer_login():
    if request.method=='POST':
        email=request.form.get('email','').strip().lower(); password=request.form.get('password',''); c=db(); u=c.execute('select * from customers where email=?',(email,)).fetchone(); c.close()
        if u and check_password_hash(u['password_hash'],password): session['customer_id']=u['id']; session['customer_name']=u['name']; flash('با موفقیت وارد شدید.'); return redirect(url_for('account'))
        flash('ایمیل یا رمز عبور اشتباه است.')
    return render_template('login.html')
@app.route('/logout',methods=['POST'])
def customer_logout(): session.pop('customer_id',None); session.pop('customer_name',None); return redirect(url_for('home'))
@app.route('/account')
def account():
    if not session.get('customer_id'): return redirect(url_for('customer_login'))
    c=db(); u=c.execute('select * from customers where id=?',(session['customer_id'],)).fetchone(); orders=c.execute('select * from orders where customer_id=? order by id desc',(session['customer_id'],)).fetchall(); addresses=c.execute('select * from addresses where customer_id=?',(session['customer_id'],)).fetchall(); c.close()
    return render_template('account.html',u=u,orders=orders,addresses=addresses)
@app.route('/account/profile',methods=['POST'])
def update_profile():
    if not session.get('customer_id'): return redirect(url_for('customer_login'))
    name=request.form.get('name','').strip(); phone=request.form.get('phone','').strip()
    if not name: flash('نام نمی‌تواند خالی باشد.')
    else:
        c=db(); c.execute('update customers set name=?,phone=? where id=?',(name,phone,session['customer_id'])); c.commit(); c.close(); session['customer_name']=name; flash('پروفایل به‌روزرسانی شد.')
    return redirect(url_for('account'))
@app.route('/account/address',methods=['POST'])
def save_address():
    if not session.get('customer_id'): return redirect(url_for('customer_login'))
    title=request.form.get('title','').strip() or 'آدرس'; recipient=request.form.get('recipient','').strip(); phone=request.form.get('phone','').strip(); address=request.form.get('address','').strip(); postal=request.form.get('postal_code','').strip()
    if not recipient or not address: flash('نام گیرنده و نشانی لازم است.')
    else:
        c=db(); c.execute('insert into addresses(customer_id,title,recipient,phone,address,postal_code) values(?,?,?,?,?,?)',(session['customer_id'],title,recipient,phone,address,postal)); c.commit(); c.close(); flash('آدرس ذخیره شد.')
    return redirect(url_for('account'))
@app.route('/account/address/delete/<int:aid>',methods=['POST'])
def delete_address(aid):
    if not session.get('customer_id'): return redirect(url_for('customer_login'))
    c=db(); c.execute('delete from addresses where id=? and customer_id=?',(aid,session['customer_id'])); c.commit(); c.close(); flash('آدرس حذف شد.'); return redirect(url_for('account'))

@app.route('/admin',methods=['GET','POST'])
def admin_login():
    if request.method=='POST':
        pw=request.form.get('password',''); ok=(ADMIN_HASH and check_password_hash(ADMIN_HASH,pw)) or (ADMIN_PASSWORD and hmac.compare_digest(ADMIN_PASSWORD,pw))
        if request.form.get('username')==ADMIN_USER and ok: session['admin_logged']=True; return redirect(url_for('dashboard'))
        flash('اطلاعات ورود صحیح نیست.')
    return render_template('admin_login.html')
@app.route('/admin/logout',methods=['POST'])
def admin_logout(): session.pop('admin_logged',None); return redirect(url_for('admin_login'))
def require_admin():
    if not session.get('admin_logged'): return redirect(url_for('admin_login'))
@app.route('/admin/dashboard')
def dashboard():
    if not session.get('admin_logged'): return redirect(url_for('admin_login'))
    c=db(); orders=c.execute('select * from orders order by id desc').fetchall(); prods=c.execute('select * from products order by id desc').fetchall(); sales=c.execute("select coalesce(sum(total),0) from orders where payment_status='پرداخت شده'").fetchone()[0]; paid=c.execute("select count(*) from orders where payment_status='پرداخت شده'").fetchone()[0]; c.close(); return render_template('dashboard.html',orders=orders,prods=prods,sales=sales,paid=paid)
@app.route('/admin/product',methods=['POST'])
def save_product():
    if not session.get('admin_logged'): return redirect(url_for('admin_login'))
    try: name=request.form['name'].strip(); price=int(request.form['price']); stock=int(request.form['stock']); desc=request.form.get('description',''); cat=request.form.get('category','عمومی'); image=request.form.get('image','')
    except (ValueError,KeyError): flash('اطلاعات محصول نامعتبر است.'); return redirect(url_for('dashboard'))
    if not name or price<0 or stock<0 or len(image)>500: flash('اطلاعات محصول را بررسی کنید.'); return redirect(url_for('dashboard'))
    c=db(); pid=request.form.get('id')
    if pid: c.execute('update products set name=?,description=?,price=?,stock=?,image=?,category=? where id=?',(name,desc,price,stock,image,cat,int(pid)))
    else: c.execute('insert into products(name,description,price,stock,image,category) values(?,?,?,?,?,?)',(name,desc,price,stock,image,cat))
    c.commit(); c.close(); flash('محصول ذخیره شد.'); return redirect(url_for('dashboard'))
@app.route('/admin/product/delete/<int:pid>',methods=['POST'])
def delete_product(pid):
    if not session.get('admin_logged'): return redirect(url_for('admin_login'))
    c=db(); c.execute('delete from products where id=?',(pid,)); c.commit(); c.close(); return redirect(url_for('dashboard'))
@app.route('/admin/order/<int:oid>',methods=['POST'])
def order_status(oid):
    if not session.get('admin_logged'): return redirect(url_for('admin_login'))
    status=request.form.get('status',''); allowed={'ثبت سفارش','در حال آماده‌سازی','ارسال شده','تحویل شده','لغو شده'}
    if status in allowed:
        c=db(); c.execute('update orders set status=? where id=?',(status,oid)); c.commit(); c.close()
    return redirect(url_for('dashboard'))
if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.environ.get('PORT',5000)))
