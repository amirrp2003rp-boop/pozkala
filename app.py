import os, sqlite3, secrets
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
DB = os.environ.get('ADMIN_DB', 'admin_panel.db')
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD_HASH = os.environ.get('ADMIN_PASSWORD_HASH')

# For first local test only: set ADMIN_PASSWORD in environment; never commit credentials.
if not ADMIN_PASSWORD_HASH and os.environ.get('ADMIN_PASSWORD'):
    ADMIN_PASSWORD_HASH = generate_password_hash(os.environ['ADMIN_PASSWORD'])


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY, name TEXT NOT NULL, price INTEGER NOT NULL, stock INTEGER NOT NULL DEFAULT 0, visible INTEGER NOT NULL DEFAULT 1)')
        c.execute('CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, customer TEXT NOT NULL, total INTEGER NOT NULL, status TEXT NOT NULL DEFAULT "در انتظار بررسی", created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        if c.execute('SELECT COUNT(*) FROM products').fetchone()[0] == 0:
            c.executemany('INSERT INTO products(name,price,stock) VALUES(?,?,?)', [('پوز کارتخوان نمونه ۱', 2500000, 5), ('پوز کارتخوان نمونه ۲', 3200000, 3)])

init_db()

def admin_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not session.get('admin_logged_in'):
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return wrapped

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        user = request.form.get('username','')
        password = request.form.get('password','')
        if ADMIN_PASSWORD_HASH and user == ADMIN_USERNAME and check_password_hash(ADMIN_PASSWORD_HASH, password):
            session.clear(); session['admin_logged_in'] = True
            return redirect(url_for('dashboard'))
        flash('ورود ناموفق. تنظیمات مدیر را در محیط اجرا بررسی کنید.')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear(); return redirect(url_for('login'))

@app.route('/')
@admin_required
def dashboard():
    with db() as c:
        products = c.execute('SELECT * FROM products ORDER BY id DESC').fetchall()
        orders = c.execute('SELECT * FROM orders ORDER BY id DESC').fetchall()
        total_sales = c.execute('SELECT COALESCE(SUM(total),0) FROM orders').fetchone()[0]
    return render_template('dashboard.html', products=products, orders=orders, total_sales=total_sales)

@app.route('/products/add', methods=['POST'])
@admin_required
def add_product():
    name = request.form.get('name','').strip()
    try: price, stock = int(request.form.get('price','0')), int(request.form.get('stock','0'))
    except ValueError: price, stock = -1, -1
    if name and price >= 0 and stock >= 0:
        with db() as c: c.execute('INSERT INTO products(name,price,stock) VALUES(?,?,?)', (name,price,stock))
        flash('محصول افزوده شد.')
    else: flash('اطلاعات محصول معتبر نیست.')
    return redirect(url_for('dashboard'))

@app.route('/products/<int:pid>/delete', methods=['POST'])
@admin_required
def delete_product(pid):
    with db() as c: c.execute('DELETE FROM products WHERE id=?', (pid,))
    flash('محصول حذف شد.'); return redirect(url_for('dashboard'))

@app.route('/products/<int:pid>/toggle', methods=['POST'])
@admin_required
def toggle_product(pid):
    with db() as c: c.execute('UPDATE products SET visible=1-visible WHERE id=?', (pid,))
    return redirect(url_for('dashboard'))

@app.route('/orders/add-demo', methods=['POST'])
@admin_required
def add_demo_order():
    # Demo order entry for testing the admin interface. Replace with real store integration.
    customer=request.form.get('customer','').strip()
    try: total=int(request.form.get('total','0'))
    except ValueError: total=-1
    if customer and total>=0:
        with db() as c: c.execute('INSERT INTO orders(customer,total) VALUES(?,?)',(customer,total))
        flash('سفارش آزمایشی ثبت شد.')
    return redirect(url_for('dashboard'))

@app.route('/orders/<int:oid>/status', methods=['POST'])
@admin_required
def order_status(oid):
    status=request.form.get('status','')
    allowed=['در انتظار بررسی','تأیید شده','ارسال شده','لغو شده']
    if status in allowed:
        with db() as c: c.execute('UPDATE orders SET status=? WHERE id=?',(status,oid))
    return redirect(url_for('dashboard'))

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=int(os.environ.get('PORT','5000')))
