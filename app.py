import os, json
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app=Flask(__name__)
app.secret_key=os.environ.get("SECRET_KEY","replace-this-secret-before-deploy")
uri=os.environ.get("DATABASE_URL","sqlite:///pozkala.db")
if uri.startswith("postgres://"): uri=uri.replace("postgres://","postgresql://",1)
app.config["SQLALCHEMY_DATABASE_URI"]=uri
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"]=False
db=SQLAlchemy(app)

class User(db.Model):
    id=db.Column(db.Integer,primary_key=True); name=db.Column(db.String(120),nullable=False)
    phone=db.Column(db.String(32),unique=True,nullable=False); password=db.Column(db.String(255),nullable=False)
    is_admin=db.Column(db.Boolean,default=False)
class Product(db.Model):
    id=db.Column(db.Integer,primary_key=True); name=db.Column(db.String(200),nullable=False)
    slug=db.Column(db.String(220),unique=True,nullable=False); description=db.Column(db.Text,default="")
    price=db.Column(db.Integer,default=0); stock=db.Column(db.Integer,default=0)
    category=db.Column(db.String(120),default="عمومی"); image=db.Column(db.String(500),default="")
    active=db.Column(db.Boolean,default=True)
class Address(db.Model):
    id=db.Column(db.Integer,primary_key=True); user_id=db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    title=db.Column(db.String(120),default=""); details=db.Column(db.Text,nullable=False); postal=db.Column(db.String(32),default="")
class Order(db.Model):
    id=db.Column(db.Integer,primary_key=True); user_id=db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    total=db.Column(db.Integer,default=0); status=db.Column(db.String(50),default="ثبت شده")
    created=db.Column(db.DateTime,default=datetime.utcnow); details=db.Column(db.Text,default=""); address=db.Column(db.Text,default="")
class Favorite(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    product_id=db.Column(db.Integer,db.ForeignKey("product.id"),nullable=False)
    __table_args__=(db.UniqueConstraint("user_id","product_id"),)

class OrderItem(db.Model):
    id=db.Column(db.Integer,primary_key=True); order_id=db.Column(db.Integer,db.ForeignKey("order.id"),nullable=False)
    product_id=db.Column(db.Integer); name=db.Column(db.String(200)); price=db.Column(db.Integer); qty=db.Column(db.Integer)

def admin_required():
    if not session.get("admin"): abort(403)
def current_user():
    return db.session.get(User,session.get("user_id")) if session.get("user_id") else None

@app.context_processor
def inject():
    return dict(cart=session.get("cart",{}), customer=current_user())

@app.route("/")
def home():
    products=Product.query.filter_by(active=True).order_by(Product.id.desc()).all()
    return render_template("home.html",products=products)
@app.route("/product/<slug>")
def product(slug):
    p=Product.query.filter_by(slug=slug,active=True).first_or_404()
    return render_template("product.html",p=p)
@app.route("/search")
def search():
    q=request.args.get("q","").strip()
    products=Product.query.filter(Product.active==True,Product.name.contains(q)).all() if q else []
    return render_template("home.html",products=products,search_query=q)
@app.route("/cart")
def cart_view():
    items=[]; total=0
    for pid,qty in session.get("cart",{}).items():
        p=db.session.get(Product,int(pid))
        if p and qty>0: items.append((p,qty)); total+=p.price*qty
    return render_template("cart.html",items=items,total=total)
@app.post("/cart/add/<int:pid>")
def cart_add(pid):
    p=Product.query.get_or_404(pid)
    cart=session.get("cart",{}); cart[str(pid)]=min(p.stock,max(1,int(cart.get(str(pid),0))+int(request.form.get("qty",1))))
    session["cart"]=cart; flash("محصول به سبد خرید اضافه شد.")
    return redirect(request.referrer or url_for("cart_view"))
@app.post("/cart/remove/<int:pid>")
def cart_remove(pid):
    cart=session.get("cart",{}); cart.pop(str(pid),None); session["cart"]=cart
    return redirect(url_for("cart_view"))
@app.route("/register",methods=["GET","POST"])
def register():
    if request.method=="POST":
        name=request.form.get("name","").strip(); phone=request.form.get("phone","").strip(); password=request.form.get("password","")
        if len(password)<8 or not name or not phone: flash("اطلاعات کامل و رمز حداقل ۸ کاراکتر وارد کنید.")
        elif User.query.filter_by(phone=phone).first(): flash("این شماره قبلاً ثبت شده.")
        else:
            u=User(name=name,phone=phone,password=generate_password_hash(password)); db.session.add(u); db.session.commit()
            session["user_id"]=u.id; return redirect(url_for("account"))
    return render_template("auth.html",register=True)
@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        u=User.query.filter_by(phone=request.form.get("phone","")).first()
        if u and check_password_hash(u.password,request.form.get("password","")):
            session["user_id"]=u.id; return redirect(url_for("account"))
        flash("شماره موبایل یا رمز عبور اشتباه است.")
    return render_template("auth.html",register=False)
@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("home"))
@app.route("/account")
def account():
    u=current_user()
    if not u: return redirect(url_for("login"))
    orders=Order.query.filter_by(user_id=u.id).order_by(Order.created.desc()).all()
    addresses=Address.query.filter_by(user_id=u.id).all()
    return render_template("account.html",u=u,orders=orders,addresses=addresses,fav_products=fav_products)
@app.post("/account/address")
def add_address():
    u=current_user()
    if not u: return redirect(url_for("login"))
    db.session.add(Address(user_id=u.id,title=request.form.get("title",""),details=request.form.get("details",""),postal=request.form.get("postal","")))
    db.session.commit(); return redirect(url_for("account"))
@app.post("/checkout")
def checkout():
    u=current_user()
    if not u: flash("برای ثبت سفارش وارد حساب شوید."); return redirect(url_for("login"))
    cart=session.get("cart",{}); items=[]; total=0
    for pid,qty in cart.items():
        p=db.session.get(Product,int(pid))
        if p and p.active and p.stock>=qty: items.append((p,qty)); total+=p.price*qty
    if not items: flash("سبد خرید خالی است یا موجودی کافی نیست."); return redirect(url_for("cart_view"))
    address=request.form.get("address","").strip()
    if not address: flash("آدرس ارسال را وارد کنید."); return redirect(url_for("cart_view"))
    o=Order(user_id=u.id,total=total,address=address,details="ثبت سفارش بدون پرداخت آنلاین")
    db.session.add(o); db.session.flush()
    for p,qty in items:
        p.stock-=qty; db.session.add(OrderItem(order_id=o.id,product_id=p.id,name=p.name,price=p.price,qty=qty))
    db.session.commit(); session["cart"]={}; flash("سفارش ثبت شد. پرداخت آنلاین هنوز متصل نشده است.")
    return redirect(url_for("account"))
@app.route("/order/<int:oid>")
def order_detail(oid):
    u=current_user()
    if not u: return redirect(url_for("login"))
    o=Order.query.get_or_404(oid)
    if o.user_id!=u.id: abort(403)
    items=OrderItem.query.filter_by(order_id=o.id).all()
    return render_template("order.html",o=o,items=items)
@app.route("/admin")
@app.route("/admin/dashboard")
def admin():
    admin_required()
    return render_template("admin.html",products=Product.query.order_by(Product.id.desc()).all(),orders=Order.query.order_by(Order.created.desc()).all(),users=User.query.all())
@app.post("/admin/product")
def save_product():
    admin_required()
    pid=request.form.get("id")
    p=db.session.get(Product,int(pid)) if pid else Product()
    name=request.form.get("name","").strip()
    if not name: flash("نام محصول الزامی است."); return redirect(url_for("admin"))
    p.name=name; p.slug=request.form.get("slug","").strip() or f"product-{secrets.token_hex(4)}"
    p.description=request.form.get("description",""); p.price=max(0,int(request.form.get("price",0)))
    p.stock=max(0,int(request.form.get("stock",0))); p.category=request.form.get("category","عمومی")
    p.image=request.form.get("image",""); p.active=True
    db.session.add(p); db.session.commit(); return redirect(url_for("admin"))
@app.post("/admin/product/delete/<int:pid>")
def delete_product(pid):
    admin_required(); p=Product.query.get_or_404(pid); db.session.delete(p); db.session.commit(); return redirect(url_for("admin"))
@app.post("/admin/order/<int:oid>")
def update_order(oid):
    admin_required(); o=Order.query.get_or_404(oid); o.status=request.form.get("status","ثبت شده"); db.session.commit(); return redirect(url_for("admin"))
@app.route("/robots.txt")
def robots():
    return "User-agent: *\\nAllow: /\\nDisallow: /account\\nDisallow: /admin\\nDisallow: /cart\\nSitemap: "+request.url_root+"sitemap.xml\\n",200,{"Content-Type":"text/plain"}
@app.route("/sitemap.xml")
def sitemap():
    pages=[url_for("home",_external=True)]
    pages += [url_for("product",slug=p.slug,_external=True) for p in Product.query.filter_by(active=True)]
    xml='<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join(f"<url><loc>{x}</loc></url>" for x in pages)+"</urlset>"
    return xml,200,{"Content-Type":"application/xml"}
@app.route("/health")
def health(): return {"status":"ok"}
@app.cli.command("init-db")
def init_db():
    db.create_all()
    admin_phone=os.environ.get("ADMIN_PHONE","09900000000")
    admin_password=os.environ.get("ADMIN_PASSWORD")
    if admin_password and not User.query.filter_by(phone=admin_phone).first():
        db.session.add(User(name="مدیر",phone=admin_phone,password=generate_password_hash(admin_password),is_admin=True)); db.session.commit()
    print("Database initialized.")
@app.route("/admin-logout")
def admin_logout():
    session.pop("admin",None); session.pop("admin_user_id",None)
    return redirect(url_for("admin_login"))

@app.route("/admin-login",methods=["GET","POST"])
def admin_login():
    if request.method=="POST":
        u=User.query.filter_by(phone=request.form.get("phone")).first()
        if u and u.is_admin and check_password_hash(u.password,request.form.get("password","")):
            session["admin"]=True; session["admin_user_id"]=u.id; return redirect(url_for("admin"))
        flash("ورود مدیر ناموفق بود.")
    return render_template("admin_login.html")
if __name__=="__main__":
    with app.app_context(): db.create_all()
    app.run()
