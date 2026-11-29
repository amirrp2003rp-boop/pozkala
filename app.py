import os, sqlite3, secrets
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, g
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
DB_PATH = os.environ.get("DATABASE_PATH", "pozkala.db")

PRODUCTS = [
    {"id": 1, "name": "دستگاه کارتخوان سیار", "price": 1850000, "desc": "مناسب فروشگاه و کسب‌وکار"},
    {"id": 2, "name": "دستگاه کارتخوان رومیزی", "price": 1450000, "desc": "اتصال ثابت و استفاده آسان"},
    {"id": 3, "name": "پایه کارتخوان", "price": 180000, "desc": "پایه نگهدارنده دستگاه"},
    {"id": 4, "name": "رول کاغذ حرارتی", "price": 85000, "desc": "بسته ۱۰ عددی"},
    {"id": 5, "name": "کیف محافظ کارتخوان", "price": 120000, "desc": "محافظت در حمل‌ونقل"},
    {"id": 6, "name": "شارژر کارتخوان", "price": 220000, "desc": "لوازم جانبی"}
]

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            items TEXT NOT NULL, total INTEGER NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("برای ادامه ابتدا وارد حساب کاربری شوید.")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

@app.context_processor
def common():
    cart = session.get("cart", {})
    count = sum(int(v) for v in cart.values())
    return {"cart_count": count, "products": PRODUCTS}

@app.route("/")
def home():
    return render_template("home.html")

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
                db().execute("INSERT INTO users(username,password_hash) VALUES(?,?)",
                             (username, generate_password_hash(password)))
                db().commit()
                user = db().execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
                session["user_id"], session["username"] = user["id"], username
                flash("حساب شما ساخته شد.")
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
            session["user_id"], session["username"] = user["id"], user["username"]
            return redirect(url_for("account"))
        flash("نام کاربری یا رمز عبور اشتباه است.")
    return render_template("auth.html", mode="login")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/add/<int:product_id>", methods=["POST"])
def add(product_id):
    if not any(p["id"] == product_id for p in PRODUCTS):
        return redirect(url_for("home"))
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
    for p in PRODUCTS:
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
@login_required
def checkout():
    cart_data = session.get("cart", {})
    rows, total = [], 0
    for p in PRODUCTS:
        qty = int(cart_data.get(str(p["id"]), 0))
        if qty:
            rows.append(f'{p["name"]} × {qty}')
            total += p["price"] * qty
    if not rows:
        flash("سبد خرید خالی است.")
        return redirect(url_for("cart"))
    db().execute("INSERT INTO orders(user_id,items,total) VALUES(?,?,?)",
                 (session["user_id"], "، ".join(rows), total))
    db().commit()
    session["cart"] = {}
    flash("سفارش آزمایشی شما ثبت شد. پرداخت آنلاین فعال نیست.")
    return redirect(url_for("orders"))

@app.route("/account")
@login_required
def account():
    return render_template("account.html")

@app.route("/orders")
@login_required
def orders():
    data = db().execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC",
                        (session["user_id"],)).fetchall()
    return render_template("orders.html", orders=data)

init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
