import os, sqlite3, secrets, json
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, g, abort
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
DB_PATH = os.environ.get("DATABASE_PATH", "pozkala.db")

SEED_PRODUCTS = [
    ("دستگاه کارتخوان سیار", 1850000, "مناسب فروشگاه و کسب‌وکار"),
    ("دستگاه کارتخوان رومیزی", 1450000, "اتصال ثابت و استفاده آسان"),
    ("پایه کارتخوان", 180000, "پایه نگهدارنده دستگاه"),
    ("رول کاغذ حرارتی", 85000, "بسته ۱۰ عددی"),
    ("کیف محافظ کارتخوان", 120000, "محافظت در حمل‌ونقل"),
    ("شارژر کارتخوان", 220000, "لوازم جانبی")
]

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close_db(error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'customer',
            shop_name TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        # Safe migrations for an earlier customer-only version.
        cols = [r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
        if "role" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'customer'")
        if "shop_name" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN shop_name TEXT DEFAULT ''")
        conn.execute("""CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            seller_id INTEGER,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            description TEXT DEFAULT '',
            approved INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(seller_id) REFERENCES users(id))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            items TEXT NOT NULL,
            total INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            seller_id INTEGER,
            product_name TEXT NOT NULL,
            qty INTEGER NOT NULL,
            unit_price INTEGER NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders(id),
            FOREIGN KEY(product_id) REFERENCES products(id))""")
        count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if count == 0:
            conn.executemany("INSERT INTO products(seller_id,name,price,description,approved) VALUES(NULL,?,?,?,1)", SEED_PRODUCTS)
        # Admin is created only when credentials are explicitly set in Render environment.
        admin_name = os.environ.get("ADMIN_USERNAME")
        admin_pass = os.environ.get("ADMIN_PASSWORD")
        if admin_name and admin_pass:
            found = conn.execute("SELECT id FROM users WHERE username=?", (admin_name,)).fetchone()
            if not found:
                conn.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                             (admin_name, generate_password_hash(admin_pass), "admin"))
            else:
                conn.execute("UPDATE users SET role='admin' WHERE username=?", (admin_name,))
        conn.commit()

def role_required(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not session.get("user_id"):
                flash("ابتدا وارد حساب کاربری شوید.")
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return deco

@app.context_processor
def common():
    cart = session.get("cart", {})
    return {"cart_count": sum(int(v) for v in cart.values())}

@app.route("/")
def home():
    items = db().execute("SELECT * FROM products WHERE approved=1 ORDER BY id DESC").fetchall()
    return render_template("home.html", products=items)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not (3 <= len(username) <= 40) or not username.replace("_","").isalnum():
            flash("نام کاربری باید ۳ تا ۴۰ حرف یا عدد انگلیسی یا زیرخط باشد.")
        elif len(password) < 8:
            flash("رمز عبور باید حداقل ۸ کاراکتر باشد.")
        else:
            try:
                db().execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                             (username, generate_password_hash(password), "customer"))
                db().commit()
                user = db().execute("SELECT id,role FROM users WHERE username=?", (username,)).fetchone()
                session.update(user_id=user["id"], username=username, role=user["role"])
                flash("حساب مشتری ساخته شد.")
                return redirect(url_for("account"))
            except sqlite3.IntegrityError:
                flash("این نام کاربری قبلاً ثبت شده است.")
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session.update(user_id=user["id"], username=user["username"], role=user["role"])
            return redirect(url_for("dashboard"))
        flash("نام کاربری یا رمز عبور اشتباه است.")
    return render_template("auth.html", mode="login")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/dashboard")
def dashboard():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    role = session.get("role")
    if role == "admin": return redirect(url_for("admin_panel"))
    if role == "seller": return redirect(url_for("seller_panel"))
    if role == "seller_pending":
        flash("درخواست فروشندگی شما در انتظار تأیید مدیر است.")
    return redirect(url_for("account"))

@app.route("/account")
@role_required("customer", "seller_pending", "seller", "admin")
def account():
    return render_template("account.html")

@app.route("/seller/apply", methods=["GET", "POST"])
@role_required("customer")
def seller_apply():
    if request.method == "POST":
        shop = request.form.get("shop_name", "").strip()
        if len(shop) < 2:
            flash("نام فروشگاه را وارد کنید.")
        else:
            db().execute("UPDATE users SET role='seller_pending',shop_name=? WHERE id=?", (shop, session["user_id"]))
            db().commit()
            session["role"] = "seller_pending"
            flash("درخواست فروشندگی ثبت شد و پس از بررسی مدیر فعال می‌شود.")
            return redirect(url_for("dashboard"))
    return render_template("seller_apply.html")

@app.route("/seller")
@role_required("seller")
def seller_panel():
    products = db().execute("SELECT * FROM products WHERE seller_id=? ORDER BY id DESC", (session["user_id"],)).fetchall()
    orders = db().execute("""SELECT oi.*, o.created_at, o.id AS order_id
        FROM order_items oi JOIN orders o ON o.id=oi.order_id
        WHERE oi.seller_id=? ORDER BY o.id DESC""", (session["user_id"],)).fetchall()
    return render_template("seller.html", products=products, orders=orders)

@app.route("/seller/products/new", methods=["GET", "POST"])
@role_required("seller")
def seller_product_new():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        desc = request.form.get("description", "").strip()
        try: price = int(request.form.get("price", "0"))
        except ValueError: price = 0
        if len(name) < 2 or price < 1:
            flash("نام محصول و قیمت معتبر وارد کنید.")
        else:
            db().execute("INSERT INTO products(seller_id,name,price,description,approved) VALUES(?,?,?,?,0)",
                         (session["user_id"], name, price, desc))
            db().commit()
            flash("محصول ثبت شد و پس از تأیید مدیر در فروشگاه نمایش داده می‌شود.")
            return redirect(url_for("seller_panel"))
    return render_template("product_new.html")

@app.route("/admin")
@role_required("admin")
def admin_panel():
    users = db().execute("SELECT id,username,role,shop_name,created_at FROM users ORDER BY id DESC").fetchall()
    products = db().execute("""SELECT p.*,u.username,u.shop_name FROM products p
        LEFT JOIN users u ON u.id=p.seller_id ORDER BY p.id DESC""").fetchall()
    orders = db().execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    stats = {
        "users": db().execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "pending": db().execute("SELECT COUNT(*) FROM users WHERE role='seller_pending'").fetchone()[0],
        "products": db().execute("SELECT COUNT(*) FROM products").fetchone()[0],
        "orders": len(orders)
    }
    return render_template("admin.html", users=users, products=products, orders=orders, stats=stats)

@app.route("/admin/seller/<int:user_id>/<action>", methods=["POST"])
@role_required("admin")
def admin_seller_action(user_id, action):
    if action not in ("approve", "reject"): abort(400)
    role = "seller" if action == "approve" else "customer"
    db().execute("UPDATE users SET role=? WHERE id=? AND role='seller_pending'", (role, user_id))
    db().commit()
    flash("وضعیت درخواست فروشنده به‌روزرسانی شد.")
    return redirect(url_for("admin_panel"))

@app.route("/admin/product/<int:product_id>/<action>", methods=["POST"])
@role_required("admin")
def admin_product_action(product_id, action):
    if action not in ("approve", "hide"): abort(400)
    approved = 1 if action == "approve" else 0
    db().execute("UPDATE products SET approved=? WHERE id=?", (approved, product_id))
    db().commit()
    flash("وضعیت محصول به‌روزرسانی شد.")
    return redirect(url_for("admin_panel"))

@app.route("/add/<int:product_id>", methods=["POST"])
def add(product_id):
    p = db().execute("SELECT id FROM products WHERE id=? AND approved=1", (product_id,)).fetchone()
    if not p: return redirect(url_for("home"))
    cart = session.get("cart", {})
    key = str(product_id)
    cart[key] = int(cart.get(key, 0)) + 1
    session["cart"] = cart
    flash("محصول به سبد خرید اضافه شد.")
    return redirect(url_for("home"))

@app.route("/cart")
def cart():
    items, total = [], 0
    cart_data = session.get("cart", {})
    for p in db().execute("SELECT * FROM products WHERE approved=1").fetchall():
        qty = int(cart_data.get(str(p["id"]), 0))
        if qty:
            line = p["price"] * qty
            items.append({"product": p, "qty": qty, "line": line})
            total += line
    return render_template("cart.html", items=items, total=total)

@app.route("/remove/<int:product_id>", methods=["POST"])
def remove(product_id):
    cart_data = session.get("cart", {})
    cart_data.pop(str(product_id), None)
    session["cart"] = cart_data
    return redirect(url_for("cart"))

@app.route("/checkout", methods=["POST"])
@role_required("customer", "seller", "admin")
def checkout():
    cart_data = session.get("cart", {})
    rows, total, selected = [], 0, []
    for p in db().execute("SELECT * FROM products WHERE approved=1").fetchall():
        qty = int(cart_data.get(str(p["id"]), 0))
        if qty:
            rows.append(f'{p["name"]} × {qty}')
            total += p["price"] * qty
            selected.append((p, qty))
    if not selected:
        flash("سبد خرید خالی است.")
        return redirect(url_for("cart"))
    cur = db().execute("INSERT INTO orders(user_id,items,total) VALUES(?,?,?)",
                       (session["user_id"], "، ".join(rows), total))
    order_id = cur.lastrowid
    for p, qty in selected:
        db().execute("""INSERT INTO order_items(order_id,product_id,seller_id,product_name,qty,unit_price)
            VALUES(?,?,?,?,?,?)""", (order_id,p["id"],p["seller_id"],p["name"],qty,p["price"]))
    db().commit()
    session["cart"] = {}
    flash("سفارش آزمایشی ثبت شد؛ پرداخت آنلاین فعال نیست.")
    return redirect(url_for("orders"))

@app.route("/orders")
@role_required("customer", "seller", "admin")
def orders():
    data = db().execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC",
                        (session["user_id"],)).fetchall()
    return render_template("orders.html", orders=data)

@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", message="دسترسی به این بخش برای نقش کاربری شما مجاز نیست."), 403

init_db()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
