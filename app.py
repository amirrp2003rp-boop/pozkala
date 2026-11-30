import os, secrets
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

app=Flask(__name__)
app.config["SECRET_KEY"]=os.environ.get("SECRET_KEY") or secrets.token_hex(32)
db_url=os.environ.get("DATABASE_URL","sqlite:///pozkala.db")
if db_url.startswith("postgres://"): db_url=db_url.replace("postgres://","postgresql://",1)
app.config["SQLALCHEMY_DATABASE_URI"]=db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"]=False
app.config["SQLALCHEMY_ENGINE_OPTIONS"]={"pool_pre_ping":True} if db_url.startswith("postgresql") else {}
db=SQLAlchemy(app)

class User(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    email=db.Column(db.String(180),unique=True,nullable=False)
    password=db.Column(db.String(255),nullable=False)
    is_admin=db.Column(db.Boolean,default=False)
    created_at=db.Column(db.DateTime,default=datetime.utcnow)
class Category(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    name=db.Column(db.String(120),nullable=False)
    slug=db.Column(db.String(120),unique=True,nullable=False)
class Product(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    name=db.Column(db.String(180),nullable=False)
    slug=db.Column(db.String(180),unique=True,nullable=False)
    description=db.Column(db.Text,default="")
    price=db.Column(db.Integer,nullable=False,default=0)
    stock=db.Column(db.Integer,nullable=False,default=0)
    image_url=db.Column(db.String(500),default="")
    category_id=db.Column(db.Integer,db.ForeignKey("category.id"))
    active=db.Column(db.Boolean,default=True)
    created_at=db.Column(db.DateTime,default=datetime.utcnow)
class CartItem(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    product_id=db.Column(db.Integer,db.ForeignKey("product.id"),nullable=False)
    quantity=db.Column(db.Integer,default=1)
class Favorite(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    product_id=db.Column(db.Integer,db.ForeignKey("product.id"),nullable=False)
class Address(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    text=db.Column(db.Text,nullable=False)
class Order(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    total=db.Column(db.Integer,nullable=False)
    status=db.Column(db.String(40),default="ثبت شده")
    created_at=db.Column(db.DateTime,default=datetime.utcnow)
class OrderItem(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    order_id=db.Column(db.Integer,db.ForeignKey("order.id"),nullable=False)
    product_name=db.Column(db.String(180),nullable=False)
    unit_price=db.Column(db.Integer,nullable=False)
    quantity=db.Column(db.Integer,nullable=False)

def current_user():
    uid=session.get("uid")
    return db.session.get(User,uid) if uid else None
@app.context_processor
def inject():
    return {"current_user":current_user(),"categories":Category.query.all()}
def login_required():
    return current_user() is not None
def admin_required():
    u=current_user()
    return bool(u and u.is_admin)

@app.route("/")
def home():
    q=request.args.get("q","").strip()
    query=Product.query.filter_by(active=True)
    if q: query=query.filter(Product.name.ilike(f"%{q}%"))
    cat=request.args.get("category")
    if cat:
        query=query.join(Category).filter(Category.slug==cat)
    sort=request.args.get("sort")
    if sort=="price": query=query.order_by(Product.price.asc())
    elif sort=="new": query=query.order_by(Product.created_at.desc())
    else: query=query.order_by(Product.id.desc())
    return render_template("home.html",products=query.limit(60).all(),q=q)
@app.route("/product/<slug>")
def product(slug):
    p=Product.query.filter_by(slug=slug,active=True).first_or_404()
    return render_template("product.html",p=p)
@app.route("/register",methods=["GET","POST"])
def register():
    if request.method=="POST":
        email=request.form.get("email","").strip().lower(); pw=request.form.get("password","")
        if not email or len(pw)<8: flash("ایمیل و رمز عبور حداقل ۸ کاراکتری لازم است."); return redirect(url_for("register"))
        if User.query.filter_by(email=email).first(): flash("این ایمیل قبلاً ثبت شده."); return redirect(url_for("register"))
        u=User(email=email,password=generate_password_hash(pw)); db.session.add(u); db.session.commit()
        session["uid"]=u.id; flash("حساب ساخته شد."); return redirect(url_for("home"))
    return render_template("auth.html",mode="register")
@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        u=User.query.filter_by(email=request.form.get("email","").strip().lower()).first()
        if u and check_password_hash(u.password,request.form.get("password","")):
            session.clear(); session["uid"]=u.id; flash("وارد شدید."); return redirect(url_for("home"))
        flash("اطلاعات ورود نادرست است.")
    return render_template("auth.html",mode="login")
@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("home"))
@app.route("/cart",methods=["GET","POST"])
def cart():
    if not login_required(): return redirect(url_for("login"))
    u=current_user()
    if request.method=="POST":
        pid=int(request.form.get("product_id",0)); qty=max(1,int(request.form.get("quantity",1)))
        p=db.session.get(Product,pid)
        if p and p.active and p.stock>=qty:
            item=CartItem.query.filter_by(user_id=u.id,product_id=p.id).first()
            if item: item.quantity=min(item.quantity+qty,p.stock)
            else: db.session.add(CartItem(user_id=u.id,product_id=p.id,quantity=qty))
            db.session.commit()
        else: flash("موجودی کافی نیست.")
        return redirect(url_for("cart"))
    items=[]
    for i in CartItem.query.filter_by(user_id=u.id).all():
        p=db.session.get(Product,i.product_id)
        if p: items.append((i,p))
    return render_template("cart.html",items=items,total=sum(i.quantity*p.price for i,p in items))
@app.route("/cart/remove/<int:item_id>",methods=["POST"])
def cart_remove(item_id):
    if not login_required(): return redirect(url_for("login"))
    i=CartItem.query.filter_by(id=item_id,user_id=current_user().id).first_or_404()
    db.session.delete(i); db.session.commit(); return redirect(url_for("cart"))
@app.route("/checkout",methods=["POST"])
def checkout():
    if not login_required(): return redirect(url_for("login"))
    u=current_user(); items=CartItem.query.filter_by(user_id=u.id).all()
    if not items: flash("سبد خرید خالی است."); return redirect(url_for("cart"))
    total=0; snapshots=[]
    for i in items:
        p=db.session.get(Product,i.product_id)
        if not p or not p.active or p.stock<i.quantity:
            flash("موجودی یکی از کالاها تغییر کرده؛ سبد را بررسی کنید."); return redirect(url_for("cart"))
        total+=p.price*i.quantity; snapshots.append((p,i.quantity))
    order=Order(user_id=u.id,total=total,status="ثبت شده")
    db.session.add(order); db.session.flush()
    for p,qty in snapshots:
        db.session.add(OrderItem(order_id=order.id,product_name=p.name,unit_price=p.price,quantity=qty))
        p.stock-=qty
    CartItem.query.filter_by(user_id=u.id).delete()
    db.session.commit()
    flash("سفارش ثبت شد؛ پرداخت آنلاین هنوز متصل نیست.")
    return redirect(url_for("orders"))
@app.route("/orders")
def orders():
    if not login_required(): return redirect(url_for("login"))
    return render_template("orders.html",orders=Order.query.filter_by(user_id=current_user().id).order_by(Order.created_at.desc()).all())
@app.route("/favorites",methods=["GET","POST"])
def favorites():
    if not login_required(): return redirect(url_for("login"))
    u=current_user()
    if request.method=="POST":
        pid=int(request.form.get("product_id",0)); f=Favorite.query.filter_by(user_id=u.id,product_id=pid).first()
        if f: db.session.delete(f)
        else: db.session.add(Favorite(user_id=u.id,product_id=pid))
        db.session.commit(); return redirect(url_for("favorites"))
    products=[db.session.get(Product,f.product_id) for f in Favorite.query.filter_by(user_id=u.id).all()]
    return render_template("favorites.html",products=[p for p in products if p])
@app.route("/account",methods=["GET","POST"])
def account():
    if not login_required(): return redirect(url_for("login"))
    u=current_user()
    if request.method=="POST":
        text=request.form.get("address","").strip()
        if text: db.session.add(Address(user_id=u.id,text=text)); db.session.commit()
    return render_template("account.html",addresses=Address.query.filter_by(user_id=u.id).all())
@app.route("/admin")
def admin():
    if not admin_required(): return redirect(url_for("login"))
    return render_template("admin.html",products=Product.query.order_by(Product.id.desc()).all(),orders=Order.query.order_by(Order.created_at.desc()).limit(30).all())
@app.route("/admin/product",methods=["POST"])
def admin_product():
    if not admin_required(): return redirect(url_for("login"))
    pid=request.form.get("id")
    p=db.session.get(Product,int(pid)) if pid else None
    name=request.form.get("name","").strip(); slug=request.form.get("slug","").strip()
    try: price=int(request.form.get("price",0)); stock=int(request.form.get("stock",0))
    except ValueError: flash("قیمت و موجودی باید عدد باشند."); return redirect(url_for("admin"))
    if not name or not slug or price<0 or stock<0: flash("اطلاعات محصول معتبر نیست."); return redirect(url_for("admin"))
    if not p: p=Product(name=name,slug=slug); db.session.add(p)
    p.name=name;p.slug=slug;p.price=price;p.stock=stock;p.description=request.form.get("description","");p.image_url=request.form.get("image_url","");p.active=True
    db.session.commit(); return redirect(url_for("admin"))
@app.route("/admin/product/<int:pid>/delete",methods=["POST"])
def admin_delete(pid):
    if not admin_required(): return redirect(url_for("login"))
    p=db.session.get(Product,pid)
    if p: p.active=False; db.session.commit()
    return redirect(url_for("admin"))
@app.route("/admin/order/<int:oid>",methods=["POST"])
def admin_order(oid):
    if not admin_required(): return redirect(url_for("login"))
    o=db.session.get(Order,oid)
    if o: o.status=request.form.get("status","ثبت شده"); db.session.commit()
    return redirect(url_for("admin"))
@app.route("/sitemap.xml")
def sitemap():
    products=Product.query.filter_by(active=True).all()
    urls=[url_for("home",_external=True)]+[url_for("product",slug=p.slug,_external=True) for p in products]
    return render_template("sitemap.xml",urls=urls),200,{"Content-Type":"application/xml"}
@app.route("/robots.txt")
def robots():
    return "User-agent: *\\nAllow: /\\nDisallow: /admin\\nSitemap: "+url_for("sitemap",_external=True)+"\\n",200,{"Content-Type":"text/plain"}
@app.cli.command("create-admin")
def create_admin():
    email=os.environ.get("ADMIN_EMAIL","admin@example.com")
    password=os.environ.get("ADMIN_PASSWORD")
    if not password: raise SystemExit("Set ADMIN_PASSWORD environment variable first")
    u=User.query.filter_by(email=email).first()
    if not u: u=User(email=email,password=generate_password_hash(password),is_admin=True); db.session.add(u)
    else: u.is_admin=True; u.password=generate_password_hash(password)
    db.session.commit(); print("Admin account configured:",email)
@app.cli.command("init-db")
def init_db():
    db.create_all(); print("Database tables created/checked.")
with app.app_context():
    db.create_all()
    if not Category.query.first():
        for name,slug in [("موبایل","mobile"),("کالای دیجیتال","digital"),("خانه","home"),("مد و پوشاک","fashion")]:
            db.session.add(Category(name=name,slug=slug))
        db.session.commit()
if __name__=="__main__": app.run()
