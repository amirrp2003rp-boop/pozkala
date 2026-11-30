import os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.utils import secure_filename

app=Flask(__name__)
app.secret_key=os.environ.get("SECRET_KEY","change-this-secret-before-production")
db_url=os.environ.get("DATABASE_URL","sqlite:///pozkala.db")
if db_url.startswith("postgres://"): db_url=db_url.replace("postgres://","postgresql://",1)
app.config["SQLALCHEMY_DATABASE_URI"]=db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"]=False
app.config["UPLOAD_FOLDER"]=os.path.join(app.root_path,"static","uploads")
os.makedirs(app.config["UPLOAD_FOLDER"],exist_ok=True)
db=SQLAlchemy(app)

class Product(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    title=db.Column(db.String(160),nullable=False)
    price=db.Column(db.Integer,nullable=False,default=0)
    stock=db.Column(db.Integer,nullable=False,default=0)
    description=db.Column(db.Text,default="")
    image=db.Column(db.String(255),default="")
class Repair(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    name=db.Column(db.String(120),nullable=False)
    phone=db.Column(db.String(30),nullable=False)
    model=db.Column(db.String(120),nullable=False)
    issue=db.Column(db.Text,nullable=False)
    status=db.Column(db.String(40),default="ثبت درخواست")
    created=db.Column(db.DateTime,default=datetime.utcnow)
class Order(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    customer=db.Column(db.String(120),nullable=False)
    phone=db.Column(db.String(30),nullable=False)
    details=db.Column(db.Text,nullable=False)
    status=db.Column(db.String(40),default="ثبت سفارش")
    created=db.Column(db.DateTime,default=datetime.utcnow)

@app.context_processor
def common():
    return {"phone":"09935993018","social":"https://binom.ir/u/kafinet1/"}

@app.route("/")
def index():
    products=Product.query.order_by(Product.id.desc()).all()
    return render_template("index.html",products=products)

@app.route("/product/<int:pid>")
def product(pid):
    p=Product.query.get_or_404(pid)
    return render_template("product.html",p=p)

@app.route("/repairs",methods=["GET","POST"])
def repairs():
    if request.method=="POST":
        name=request.form.get("name","").strip()
        phone_num=request.form.get("phone","").strip()
        model=request.form.get("model","").strip()
        issue=request.form.get("issue","").strip()
        if all([name,phone_num,model,issue]):
            db.session.add(Repair(name=name,phone=phone_num,model=model,issue=issue))
            db.session.commit()
            flash("درخواست تعمیر ثبت شد. برای پیگیری، شماره تماس خود را نگه دارید.")
            return redirect(url_for("repairs"))
        flash("همه فیلدها را تکمیل کنید.")
    return render_template("repairs.html")

@app.route("/order",methods=["GET","POST"])
def order():
    if request.method=="POST":
        name=request.form.get("name","").strip(); phone_num=request.form.get("phone","").strip()
        details=request.form.get("details","").strip()
        if name and phone_num and details:
            db.session.add(Order(customer=name,phone=phone_num,details=details))
            db.session.commit()
            flash("سفارش شما ثبت شد. پرداخت آنلاین هنوز فعال نیست؛ برای هماهنگی تماس می‌گیریم.")
            return redirect(url_for("order"))
        flash("فیلدها را تکمیل کنید.")
    return render_template("order.html")

@app.route("/track",methods=["GET","POST"])
def track():
    repairs=[]; orders=[]
    if request.method=="POST":
        phone_num=request.form.get("phone","").strip()
        repairs=Repair.query.filter_by(phone=phone_num).order_by(Repair.created.desc()).all()
        orders=Order.query.filter_by(phone=phone_num).order_by(Order.created.desc()).all()
    return render_template("track.html",repairs=repairs,orders=orders)

def admin_ok(): return session.get("admin") is True
@app.route("/admin",methods=["GET","POST"])
def admin():
    if request.method=="POST":
        password=request.form.get("password","")
        if password and password==os.environ.get("ADMIN_PASSWORD",""):
            session["admin"]=True
            return redirect(url_for("admin"))
        flash("رمز مدیریت نامعتبر است.")
    if not admin_ok(): return render_template("admin_login.html")
    return render_template("admin.html",products=Product.query.all(),repairs=Repair.query.order_by(Repair.created.desc()).all(),orders=Order.query.order_by(Order.created.desc()).all())

@app.route("/admin/logout")
def admin_logout():
    session.clear(); return redirect(url_for("index"))

@app.route("/admin/product",methods=["POST"])
def admin_product():
    if not admin_ok(): return redirect(url_for("admin"))
    title=request.form.get("title","").strip()
    try: price=int(request.form.get("price",0)); stock=int(request.form.get("stock",0))
    except ValueError: flash("قیمت و موجودی باید عدد باشند."); return redirect(url_for("admin"))
    if not title: flash("نام محصول الزامی است."); return redirect(url_for("admin"))
    image_name=""
    f=request.files.get("image")
    if f and f.filename:
        image_name=secure_filename(f.filename)
        f.save(os.path.join(app.config["UPLOAD_FOLDER"],image_name))
    db.session.add(Product(title=title,price=price,stock=stock,description=request.form.get("description",""),image=image_name))
    db.session.commit(); flash("محصول اضافه شد."); return redirect(url_for("admin"))

@app.route("/admin/product/delete/<int:pid>",methods=["POST"])
def delete_product(pid):
    if not admin_ok(): return redirect(url_for("admin"))
    p=Product.query.get_or_404(pid); db.session.delete(p); db.session.commit()
    flash("محصول حذف شد."); return redirect(url_for("admin"))

@app.route("/admin/status/<kind>/<int:rid>",methods=["POST"])
def status(kind,rid):
    if not admin_ok(): return redirect(url_for("admin"))
    choices=["ثبت درخواست","در حال بررسی","در حال تعمیر","آماده تحویل","تکمیل‌شده"] if kind=="repair" else ["ثبت سفارش","در حال پردازش","ارسال‌شده","تحویل‌شده"]
    new=request.form.get("status")
    if kind=="repair": obj=Repair.query.get_or_404(rid)
    elif kind=="order": obj=Order.query.get_or_404(rid); choices=["ثبت سفارش","در حال پردازش","ارسال‌شده","تحویل‌شده"]
    else: return "Not found",404
    if new in choices: obj.status=new; db.session.commit()
    return redirect(url_for("admin"))

@app.route("/admin/order",methods=["POST"])
def admin_order():
    if not admin_ok(): return redirect(url_for("admin"))
    name=request.form.get("customer","").strip(); ph=request.form.get("phone","").strip(); detail=request.form.get("details","").strip()
    if name and ph and detail: db.session.add(Order(customer=name,phone=ph,details=detail)); db.session.commit()
    return redirect(url_for("admin"))

@app.route("/robots.txt")
def robots(): return "User-agent: *\\nAllow: /\\n",200,{"Content-Type":"text/plain"}
@app.route("/sitemap.xml")
def sitemap():
    urls=[url_for("index",_external=True),url_for("repairs",_external=True),url_for("track",_external=True)]
    urls += [url_for("product",pid=p.id,_external=True) for p in Product.query.all()]
    return render_template("sitemap.xml",urls=urls),200,{"Content-Type":"application/xml"}
@app.errorhandler(404)
def notfound(e): return render_template("error.html",code=404),404
@app.errorhandler(500)
def internal(e):
    db.session.rollback(); return render_template("error.html",code=500),500

# Critical fix for the missing product table: initialize schema during app startup.
with app.app_context():
    db.create_all()

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)))
