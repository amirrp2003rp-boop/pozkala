import os, re, secrets, io, hmac, hashlib
from datetime import datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, send_file, jsonify, Response, g
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import text as sql_text

app = Flask(__name__)
# Render terminates HTTPS at its trusted reverse proxy. Trust only the single
# proxy hop for client IP and scheme; never read X-Forwarded-For directly.
if os.environ.get("RENDER"):
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0, x_port=0, x_prefix=0)

def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")

secret = os.environ.get("SECRET_KEY")
if not secret and env_bool("RENDER"):
    raise RuntimeError("SECRET_KEY must be configured in production")
app.secret_key = secret or "local-development-only-change-me"

database_url = (os.environ.get("DATABASE_URL") or "").strip()
if database_url.startswith("postgres://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgres://"):]
elif database_url.startswith("postgresql://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]
elif database_url.startswith("postgresql+psycopg2://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgresql+psycopg2://"):]

# Never silently fall back to a fresh temporary SQLite database in production.
if env_bool("RENDER") and not database_url:
    raise RuntimeError("DATABASE_URL is missing. Attach the existing persistent PostgreSQL database before deploying.")
if not database_url:
    database_url = "sqlite:///" + os.path.join(app.instance_path, "pozkala-dev.db")
os.makedirs(app.instance_path, exist_ok=True)

app.config.update(
    SQLALCHEMY_DATABASE_URI=database_url,
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 300},
    # The request cap must exceed the per-file cap because multipart requests
    # also contain boundaries and ordinary form fields.
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,
    # Bound non-file fields while leaving enough room for Persian descriptions.
    MAX_FORM_MEMORY_SIZE=1024 * 1024,
    MAX_FORM_PARTS=12,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=env_bool("RENDER"),
    SESSION_COOKIE_PATH="/",
    SESSION_COOKIE_DOMAIN=None,
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
    SESSION_REFRESH_EACH_REQUEST=False,
    MAX_IMAGE_PIXELS=6_000_000,
    SEND_FILE_MAX_AGE_DEFAULT=timedelta(days=7),
)
app.config["UPLOAD_FOLDER"] = os.path.join(app.root_path, "static", "uploads")
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
Image.MAX_IMAGE_PIXELS = app.config["MAX_IMAGE_PIXELS"]
db = SQLAlchemy(app)

def format_price_fa(value):
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        number = 0
    formatted = f"{number:,}"
    return formatted.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))

app.jinja_env.filters["price_fa"] = format_price_fa

class Product(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    title=db.Column(db.String(160),nullable=False)
    price=db.Column(db.Integer,nullable=False,default=0)
    stock=db.Column(db.Integer,nullable=False,default=0)
    description=db.Column(db.Text,default="")
    image=db.Column(db.String(255),default="")
    gallery_images = db.relationship("ProductGalleryImage", backref="product", lazy="select",
                                     cascade="all, delete-orphan", order_by="ProductGalleryImage.sort_order")

class ProductImage(db.Model):
    __tablename__ = "product_image"
    product_id = db.Column(db.Integer, db.ForeignKey("product.id", ondelete="CASCADE"), primary_key=True)
    data = db.Column(db.LargeBinary, nullable=False)
    mime_type = db.Column(db.String(40), nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class ProductGalleryImage(db.Model):
    """Additional product photos; legacy ProductImage remains the primary image."""
    __tablename__ = "product_gallery_image"
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id", ondelete="CASCADE"), nullable=False, index=True)
    data = db.Column(db.LargeBinary, nullable=False)
    mime_type = db.Column(db.String(40), nullable=False)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class Customer(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    username=db.Column(db.String(80),nullable=False,unique=True,index=True)
    password_hash=db.Column(db.String(255),nullable=False)
    name=db.Column(db.String(120),nullable=False)
    phone=db.Column(db.String(30),nullable=False,index=True)
    created=db.Column(db.DateTime,default=datetime.utcnow)

class Repair(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    name=db.Column(db.String(120),nullable=False)
    phone=db.Column(db.String(30),nullable=False,index=True)
    model=db.Column(db.String(120),nullable=False)
    issue=db.Column(db.Text,nullable=False)
    status=db.Column(db.String(40),default="ثبت درخواست")
    created=db.Column(db.DateTime,default=datetime.utcnow)
    tracking_code=db.Column(db.String(24),unique=True,index=True)
    customer_id=db.Column(db.Integer,db.ForeignKey("customer.id"),nullable=True,index=True)
class RateLimitAttempt(db.Model):
    """Persistent, privacy-preserving rate-limit events shared by workers."""
    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True)
    key_hash = db.Column(db.String(64), nullable=False, index=True)
    attempted_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)

class Order(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    customer=db.Column(db.String(120),nullable=False)
    phone=db.Column(db.String(30),nullable=False,index=True)
    details=db.Column(db.Text,nullable=False)
    status=db.Column(db.String(40),default="ثبت سفارش")
    created=db.Column(db.DateTime,default=datetime.utcnow)
    tracking_code=db.Column(db.String(24),unique=True,index=True)
    payment_method=db.Column(db.String(30),default="coordination")
    payment_status=db.Column(db.String(30),default="در انتظار پرداخت")
    total=db.Column(db.Integer,default=0)
    customer_id=db.Column(db.Integer,db.ForeignKey("customer.id"),nullable=True,index=True)

@app.before_request
def request_diagnostics_and_csrf():
    g.csp_nonce = secrets.token_urlsafe(18)
    # Log the request before touching request.form: multipart parsing can fail
    # before the view function is entered, so this is essential for diagnosis.
    if request.method == "POST":
        app.logger.info(
            "Incoming POST path=%s content_type=%s content_length=%s",
            request.path, request.mimetype, request.content_length
        )
        sent = request.form.get("csrf_token", "")
        saved = session.get("csrf_token", "")
        if not saved or not secrets.compare_digest(sent, saved):
            app.logger.warning(
                "CSRF rejected POST path=%s token_present=%s session_token_present=%s",
                request.path, bool(sent), bool(saved)
            )
            abort(400, description="درخواست معتبر نیست؛ صفحه را تازه‌سازی کنید.")

@app.after_request
def security_headers(response):
    # Correlate browser upload attempts with the exact Flask response in Render Logs.
    if request.method == "POST":
        app.logger.info("POST completed path=%s status=%s", request.path, response.status_code)
        response.headers["Cache-Control"] = "no-store"
    # Never let browsers or shared intermediaries cache account, admin, or
    # checkout content. Other dynamic pages may vary with the session cart.
    private_paths = ("/account", "/admin", "/cart", "/checkout", "/track", "/portal", "/login", "/register", "/order")
    if request.path.startswith(private_paths):
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
    # Public crawler endpoints are deterministic and must not vary by session cookie.
    # This also prevents intermediaries from caching a personalized robots response.
    if request.path in ("/robots.txt", "/sitemap.xml", "/feeds/products.xml"):
        response.vary.discard("Cookie")
        # Do not serve a stale or session-specific crawler policy.
        if request.path == "/robots.txt":
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        else:
            response.headers.setdefault("Cache-Control", "public, max-age=300, s-maxage=300")
    else:
        response.vary.add("Cookie")
    if request.path in ("/", "/buy-pos", "/mobile-pos", "/compare", "/guide", "/about", "/contact") or request.path.startswith("/product/"):
        response.headers.setdefault("X-Robots-Tag", "index, follow, max-image-preview:large")
    elif request.path.startswith(private_paths):
        response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
    response.headers.setdefault("Origin-Agent-Cluster", "?1")
    # Nonce-based CSP: inline scripts are allowed only when the server adds
    # the per-response nonce to the exact script element. No unsafe-inline.
    nonce = getattr(g, "csp_nonce", "")
    if nonce:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            f"script-src 'self' 'nonce-{nonce}'; "
            "style-src 'self' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: https:; "
            "connect-src 'self'; "
            "form-action 'self'; "
            "base-uri 'self'; "
            "object-src 'none'; "
            "frame-src 'none'; "
            "frame-ancestors 'none'; "
            "upgrade-insecure-requests"
        )
    if request.is_secure or env_bool("RENDER"):
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response

@app.context_processor
def common():
    # XML crawler endpoints are public machine-readable resources. Do not
    # initialize CSRF/cart/customer session state while rendering them:
    # doing so emits Set-Cookie and can make the sitemap appear session-bound.
    if request.path in ("/robots.txt", "/sitemap.xml", "/feeds/products.xml"):
        return {}
    if "csrf_token" not in session: session["csrf_token"] = secrets.token_urlsafe(32)
    return {"csp_nonce": getattr(g, "csp_nonce", ""),
            "phone":os.environ.get("PUBLIC_PHONE", "09935993018"),
            "social":os.environ.get("SOCIAL_URL", "https://binom.ir/u/kafinet1/"),
            "csrf_token":session["csrf_token"], "cart_count":sum(session.get("cart",{}).values()), "current_customer":current_customer}

def valid_phone(value):
    return bool(re.fullmatch(r"[+0-9۰-۹٠-٩() -]{8,20}", value or ""))

def admin_ok():
    if session.get("admin") is not True:
        return False
    now = datetime.utcnow().timestamp()
    last = session.get("admin_last_activity")
    # Invalidate inactive administrator sessions after 30 minutes.
    if not isinstance(last, (int, float)) or now - last > 1800:
        session.clear()
        return False
    session["admin_last_activity"] = now
    return True
def current_customer():
    cid=session.get("customer_id")
    return db.session.get(Customer, cid) if cid else None
def customer_ok(): return current_customer() is not None

def make_tracking_code():
    # Longer unpredictable codes reduce collision and guessing risk.
    return secrets.token_hex(8).upper()
# Database-backed throttling is shared across Gunicorn workers and survives restarts.
# Only an HMAC digest is stored; raw IP addresses are not retained in this table.
_rate_limit_checks = 0
def tracking_rate_limited(identity, limit=15, window=300):
    global _rate_limit_checks
    now = datetime.utcnow()
    cutoff = now - timedelta(seconds=window)
    digest = hmac.new(
        app.secret_key.encode("utf-8"), str(identity).encode("utf-8"), hashlib.sha256
    ).hexdigest()
    try:
        recent = RateLimitAttempt.query.filter(
            RateLimitAttempt.key_hash == digest, RateLimitAttempt.attempted_at >= cutoff
        ).count()
        if recent >= limit:
            return True
        db.session.add(RateLimitAttempt(key_hash=digest, attempted_at=now))
        db.session.commit()
        _rate_limit_checks += 1
        # Opportunistic bounded cleanup; keeps the table small without a scheduler.
        if _rate_limit_checks % 200 == 0:
            RateLimitAttempt.query.filter(RateLimitAttempt.attempted_at < now - timedelta(days=2)).delete(synchronize_session=False)
            db.session.commit()
        return False
    except Exception:
        db.session.rollback()
        app.logger.exception("Persistent rate limiter unavailable; request denied safely")
        return True

# Used to make failed and unknown-account login checks perform a password hash
# verification too, reducing username-enumeration timing differences.
_DUMMY_PASSWORD_HASH = generate_password_hash("not-a-real-user-password-constant")


def request_client_ip():
    # ProxyFix handles Render's one trusted proxy hop. Ignore user-supplied XFF here.
    return request.remote_addr or "unknown"



def read_product_image(upload):
    """Validate and normalize a product image with conservative memory limits."""
    if upload is None or not upload.filename:
        return None, None

    max_bytes = 10 * 1024 * 1024
    try:
        raw = upload.stream.read(max_bytes + 1)
    except Exception as exc:
        app.logger.exception("Product image stream read failed")
        raise ValueError("خواندن تصویر ناموفق بود؛ دوباره فایل را انتخاب کنید.") from exc

    if not raw:
        raise ValueError("فایل تصویر خالی است.")
    if len(raw) > max_bytes:
        raise ValueError("حجم تصویر نباید بیشتر از ۱۰ مگابایت باشد.")

    try:
        source = io.BytesIO(raw)
        # Verify file structure first, then reopen for decoding. Never trust extension/MIME.
        with Image.open(source) as probe:
            if probe.format not in ("JPEG", "PNG", "WEBP"):
                raise ValueError("فرمت مجاز تصویر JPG، PNG یا WEBP است.")
            width, height = probe.size
            if width < 1 or height < 1 or width * height > app.config["MAX_IMAGE_PIXELS"]:
                raise ValueError("ابعاد تصویر بیش از حد مجاز است؛ تصویر کوچک‌تری انتخاب کنید.")
            probe.verify()

        source.seek(0)
        with Image.open(source) as original:
            if getattr(original, "is_animated", False):
                original.seek(0)
            # EXIF orientation is applied before resizing.
            oriented = ImageOps.exif_transpose(original)
            try:
                oriented.thumbnail((1200, 1200), Image.Resampling.BILINEAR)
                has_alpha = (
                    oriented.mode in ("RGBA", "LA")
                    or (oriented.mode == "P" and "transparency" in oriented.info)
                )
                converted = oriented.convert("RGBA" if has_alpha else "RGB")
                try:
                    output = io.BytesIO()
                    converted.save(output, format="WEBP", quality=76, method=3)
                    normalized = output.getvalue()
                finally:
                    converted.close()
            finally:
                if oriented is not original:
                    oriented.close()

        if not normalized:
            raise ValueError("پردازش تصویر ناموفق بود.")
        if len(normalized) > max_bytes:
            raise ValueError("حجم تصویر نهایی بیش از حد مجاز است.")
        app.logger.info("Product image normalized: input_bytes=%d output_bytes=%d", len(raw), len(normalized))
        return normalized, "image/webp"
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        app.logger.warning("Invalid product image upload: %s", type(exc).__name__)
        raise ValueError("فایل تصویر خراب یا غیرقابل‌خواندن است؛ تصویر دیگری انتخاب کنید.") from exc
    except Exception as exc:
        app.logger.exception("Unexpected product image processing failure")
        raise ValueError("پردازش تصویر ناموفق بود؛ تصویر دیگری انتخاب کنید.") from exc

def read_gallery_uploads(files, limit):
    """Validate up to the remaining number of additional product photos."""
    results = []
    for upload in files:
        if not upload or not upload.filename:
            continue
        if len(results) >= limit:
            raise ValueError(f"برای هر محصول حداکثر ۶ تصویر می‌توانید ثبت کنید.")
        results.append(read_product_image(upload))
    return results

@app.route("/product-image/<int:pid>")
def product_image(pid):
    product = Product.query.get_or_404(pid)
    stored = ProductImage.query.get(pid)
    if stored:
        return send_file(io.BytesIO(stored.data), mimetype=stored.mime_type,
                         download_name=f"product-{pid}", max_age=3600)
    if product.image and product.image != "database-image":
        return redirect(url_for("static", filename="uploads/" + os.path.basename(product.image)))
    abort(404)

@app.route("/product-gallery-image/<int:image_id>")
def product_gallery_image(image_id):
    stored = ProductGalleryImage.query.get_or_404(image_id)
    return send_file(io.BytesIO(stored.data), mimetype=stored.mime_type,
                     download_name=f"product-gallery-{image_id}", max_age=3600)

@app.route("/healthz")
def healthz():
    try:
        db.session.execute(sql_text("SELECT 1"))
        return jsonify(status="ok", database="ok"), 200
    except Exception:
        app.logger.exception("Health check database query failed")
        return jsonify(status="error", database="unavailable"), 503

@app.route("/")
def index():
    products=Product.query.order_by(Product.id.desc()).all()
    return render_template("index.html",products=products)

@app.route("/product/<int:pid>")
def product(pid):
    p=Product.query.get_or_404(pid)
    return render_template("product.html",p=p)

@app.route("/cart")
def cart():
    ids=session.get("cart",{}); products=[]; total=0
    for key, qty in ids.items():
        p=Product.query.get(int(key))
        if p:
            line=p.price*qty; total+=line; products.append({"product":p,"qty":qty,"line":line})
    return render_template("cart.html",items=products,total=total)

@app.route("/cart/add/<int:pid>",methods=["POST"])
def cart_add(pid):
    p=Product.query.get_or_404(pid)
    try: qty=max(1,min(10,int(request.form.get("quantity",1))))
    except ValueError: qty=1
    if p.stock < 1:
        flash("این محصول در حال حاضر موجود نیست."); return redirect(url_for("product",pid=pid))
    cart_data=session.get("cart",{}); cart_data[str(pid)]=min(p.stock,cart_data.get(str(pid),0)+qty)
    session["cart"]=cart_data; session.modified=True
    flash("محصول به سبد خرید اضافه شد."); return redirect(url_for("cart"))

@app.route("/cart/update",methods=["POST"])
def cart_update():
    cart_data=session.get("cart",{})
    for key in list(cart_data):
        try: qty=int(request.form.get("qty_"+key,0)); p=Product.query.get(int(key))
        except (ValueError,TypeError): qty=0; p=None
        if not p or qty<=0: cart_data.pop(key,None)
        else: cart_data[key]=min(qty,p.stock)
    session["cart"]=cart_data; session.modified=True
    return redirect(url_for("cart"))

@app.route("/checkout",methods=["GET","POST"])
def checkout():
    if not customer_ok():
        flash("برای ثبت سفارش، ابتدا وارد حساب مشتری شوید یا ثبت‌نام کنید.")
        return redirect(url_for("login"))
    cart_data=session.get("cart",{}); lines=[]; total=0
    for key,qty in cart_data.items():
        p=Product.query.get(int(key))
        if p:
            if qty>p.stock: qty=p.stock
            if qty>0: lines.append((p,qty)); total+=p.price*qty
    if not lines:
        flash("سبد خرید شما خالی است."); return redirect(url_for("index"))
    if request.method=="POST":
        if tracking_rate_limited("checkout-ip:" + request_client_ip(), limit=12, window=3600) or tracking_rate_limited("checkout-customer:" + str(session.get("customer_id")), limit=8, window=3600):
            flash("تعداد ثبت سفارش در مدت کوتاه بیش از حد مجاز است؛ کمی بعد دوباره تلاش کنید.")
            return render_template("checkout.html", items=lines, total=total, card_transfer_enabled=bool(os.environ.get("CARD_NUMBER")))
        name=request.form.get("name","").strip(); phone_num=request.form.get("phone","").strip()
        method=request.form.get("payment_method",""); note=request.form.get("note","").strip()
        if not name or not valid_phone(phone_num):
            flash("نام و شماره تماس معتبر را وارد کنید.")
        elif method not in ("coordination","card_transfer","online"):
            flash("روش پرداخت انتخاب‌شده معتبر نیست.")
        elif any(q>p.stock for p,q in lines):
            flash("موجودی یکی از محصولات تغییر کرده؛ سبد خرید را بازبینی کنید.")
        elif method=="online":
            flash("درگاه آنلاین هنوز به پذیرنده بانکی متصل نشده است. برای جلوگیری از پرداخت ناموفق، فعلاً پرداخت آنلاین فعال نیست.")
        else:
            details=" | ".join(f"{p.title} × {q}" for p,q in lines)
            if note: details += " | توضیحات: "+note[:500]
            order=Order(customer=name,phone=phone_num,details=details,status="ثبت سفارش",tracking_code=make_tracking_code(),payment_method=method,payment_status="در انتظار هماهنگی" if method=="coordination" else "در انتظار تأیید کارت‌به‌کارت",total=total,customer_id=session.get("customer_id"))
            for p,q in lines: p.stock-=q
            db.session.add(order); db.session.commit(); session["cart"]={}
            return render_template("order_success.html",order=order,card_name=os.environ.get("CARD_HOLDER_NAME",""),card_number=os.environ.get("CARD_NUMBER",""))
    return render_template("checkout.html",items=lines,total=total,card_transfer_enabled=bool(os.environ.get("CARD_NUMBER")))

@app.route("/repairs",methods=["GET","POST"])
def repairs():
    if not customer_ok():
        flash("برای ثبت درخواست تعمیر، ابتدا وارد حساب مشتری شوید یا ثبت‌نام کنید.")
        return redirect(url_for("login"))
    submitted=None
    if request.method=="POST":
        if tracking_rate_limited("repair-ip:" + request_client_ip(), limit=8, window=3600) or tracking_rate_limited("repair-customer:" + str(session.get("customer_id")), limit=5, window=3600):
            flash("تعداد درخواست تعمیر در مدت کوتاه بیش از حد مجاز است؛ کمی بعد دوباره تلاش کنید.")
            return render_template("repairs.html", submitted=None)
        name=request.form.get("name","").strip(); ph=request.form.get("phone","").strip()
        model=request.form.get("model","").strip(); issue=request.form.get("issue","").strip()
        if name and valid_phone(ph) and model and issue:
            submitted=Repair(name=name[:120],phone=ph,model=model[:120],issue=issue[:2000],tracking_code=make_tracking_code(),customer_id=session.get("customer_id"))
            db.session.add(submitted); db.session.commit()
        else:
            flash("اطلاعات واردشده کامل یا معتبر نیست.")
    return render_template("repairs.html",submitted=submitted)

@app.route("/order",methods=["GET","POST"])
def order():
    if not customer_ok():
        flash("برای ثبت سفارش، ابتدا وارد حساب مشتری شوید یا ثبت‌نام کنید.")
        return redirect(url_for("login"))
    # سازگاری با لینک‌های قدیمی: سفارش دستی بدون محصول
    if request.method=="POST":
        if tracking_rate_limited("manual-order-ip:" + request_client_ip(), limit=8, window=3600) or tracking_rate_limited("manual-order-customer:" + str(session.get("customer_id")), limit=5, window=3600):
            flash("تعداد ثبت سفارش در مدت کوتاه بیش از حد مجاز است؛ کمی بعد دوباره تلاش کنید.")
            return render_template("order.html")
        name=request.form.get("name","").strip(); ph=request.form.get("phone","").strip(); details=request.form.get("details","").strip()
        if name and valid_phone(ph) and details:
            obj=Order(customer=name,phone=ph,details=details[:2000],tracking_code=make_tracking_code(),payment_method="coordination",payment_status="در انتظار هماهنگی",customer_id=session.get("customer_id"))
            db.session.add(obj); db.session.commit(); return render_template("order_success.html",order=obj,card_name="",card_number="")
        flash("نام، شماره تماس معتبر و شرح سفارش را وارد کنید.")
    return render_template("order.html")

@app.route("/register",methods=["GET","POST"])
def register():
    if customer_ok(): return redirect(url_for("account"))
    if request.method=="POST":
        username=request.form.get("username"," ").strip().lower()
        password=request.form.get("password","")
        name=request.form.get("name","").strip()
        phone=request.form.get("phone","").strip()
        ip=request_client_ip()
        if tracking_rate_limited("register-ip:" + ip, limit=5, window=3600):
            flash("تعداد تلاش‌های ثبت‌نام از این اتصال بیش از حد مجاز است؛ بعداً دوباره تلاش کنید.")
        elif tracking_rate_limited("register-username:" + username, limit=3, window=3600):
            flash("برای این نام کاربری تلاش‌های زیادی انجام شده است؛ بعداً دوباره تلاش کنید.")
        elif not re.fullmatch(r"[a-zA-Z0-9_.-]{3,80}",username): flash("نام کاربری باید ۳ تا ۸۰ کاراکتر و فقط شامل حروف انگلیسی، عدد یا ._- باشد.")
        elif len(password)<12 or len(password)>128 or not re.search(r"[A-Za-z]",password) or not re.search(r"[0-9]",password): flash("رمز باید ۱۲ تا ۱۲۸ کاراکتر و شامل حرف انگلیسی و عدد باشد.")
        elif not name or len(name)>120 or not valid_phone(phone): flash("نام و شماره تماس معتبر وارد کنید.")
        elif Customer.query.filter_by(username=username).first(): flash("این نام کاربری قبلاً ثبت شده است.")
        else:
            try:
                c=Customer(username=username,password_hash=generate_password_hash(password),name=name,phone=phone)
                db.session.add(c); db.session.commit(); session.clear(); session["customer_id"]=c.id; session["csrf_token"]=secrets.token_urlsafe(32)
                flash("حساب شما با موفقیت ایجاد شد."); return redirect(url_for("account"))
            except Exception:
                db.session.rollback()
                app.logger.exception("Customer registration failed")
                flash("ثبت‌نام انجام نشد؛ لطفاً دوباره تلاش کنید.")
    return render_template("register.html")

@app.route("/login",methods=["GET","POST"])
def login():
    if customer_ok(): return redirect(url_for("account"))
    if request.method=="POST":
        username=request.form.get("username","").strip().lower()[:80]
        password=request.form.get("password","")
        ip=request_client_ip()
        ip_limited = tracking_rate_limited("login-ip:"+ip, limit=10, window=300)
        user_limited = tracking_rate_limited("login-user:"+username, limit=8, window=300) if username else False
        if ip_limited or user_limited:
            flash("تلاش‌های ورود بیش از حد است؛ چند دقیقه دیگر دوباره تلاش کنید.")
        else:
            c=Customer.query.filter_by(username=username).first() if username else None
            hash_to_check = c.password_hash if c else _DUMMY_PASSWORD_HASH
            password_ok = check_password_hash(hash_to_check, password[:128]) if password else False
            if c and password_ok:
                session.clear(); session["customer_id"]=c.id; session["csrf_token"]=secrets.token_urlsafe(32)
                return redirect(url_for("account"))
            flash("نام کاربری یا رمز عبور اشتباه است.")
    return render_template("login.html")

@app.route("/logout",methods=["POST"])
def logout():
    session.clear(); return redirect(url_for("index"))

@app.route("/account")
def account():
    c=current_customer()
    if not c: return redirect(url_for("login"))
    orders=Order.query.filter_by(customer_id=c.id).order_by(Order.created.desc()).all()
    repairs=Repair.query.filter_by(customer_id=c.id).order_by(Repair.created.desc()).all()
    return render_template("account.html",customer=c,orders=orders,repairs=repairs)

@app.route("/portal",methods=["GET","POST"])
@app.route("/track",methods=["GET","POST"])
def track():
    if not customer_ok():
        flash("برای پیگیری سفارش‌ها و تعمیرات، وارد حساب مشتری شوید.")
        return redirect(url_for("login"))
    c=current_customer()
    repairs=[]; orders=[]
    if request.method=="POST":
        ip=request_client_ip()
        ph=request.form.get("phone","").strip(); code=request.form.get("tracking_code","").strip().upper()
        if tracking_rate_limited("track:"+ip): flash("تعداد تلاش‌ها زیاد است. چند دقیقه دیگر دوباره تلاش کنید.")
        elif valid_phone(ph) and code:
            orders=Order.query.filter_by(customer_id=c.id,tracking_code=code,phone=ph).order_by(Order.created.desc()).all()
            repairs=Repair.query.filter_by(customer_id=c.id,tracking_code=code,phone=ph).order_by(Repair.created.desc()).all()
    return render_template("track.html",repairs=repairs,orders=orders)

@app.route("/admin",methods=["GET","POST"])
def admin():
    if request.method=="POST":
        ip=request_client_ip()
        if tracking_rate_limited("admin:"+ip, limit=8, window=300):
            flash("تعداد تلاش‌ها زیاد است. چند دقیقه دیگر تلاش کنید.")
            return render_template("admin_login.html")
        password=request.form.get("password","")
        if len(password) > 256:
            password = ""
        expected_hash=os.environ.get("ADMIN_PASSWORD_HASH","").strip()
        expected=os.environ.get("ADMIN_PASSWORD","")
        valid_admin = False
        try:
            if expected_hash:
                valid_admin = bool(password) and check_password_hash(expected_hash, password[:256])
            elif expected:
                valid_admin = bool(password) and secrets.compare_digest(password, expected)
        except (ValueError, TypeError):
            app.logger.error("ADMIN_PASSWORD_HASH is invalid; administrator login denied")
        if valid_admin:
            session.clear(); session["admin"]=True; session["admin_last_activity"]=datetime.utcnow().timestamp(); session["csrf_token"]=secrets.token_urlsafe(32)
            return redirect(url_for("admin"))
        flash("رمز مدیریت نامعتبر است یا در تنظیمات سرور تعریف نشده است.")
    if not admin_ok(): return render_template("admin_login.html")
    return render_template("admin.html",products=Product.query.order_by(Product.id.desc()).all(),repairs=Repair.query.order_by(Repair.created.desc()).all(),orders=Order.query.order_by(Order.created.desc()).all())

@app.route("/admin/logout",methods=["POST"])
def admin_logout():
    session.clear(); return redirect(url_for("index"))

@app.route("/admin/product", methods=["POST"])
def admin_product():
    app.logger.info(
        "Admin product endpoint entered: content_type=%s content_length=%s",
        request.mimetype, request.content_length
    )
    if not admin_ok():
        abort(403)

    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()

    def digits(value):
        return value.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")).replace(",", "").replace("٬", "").strip()

    try:
        price = int(digits(request.form.get("price", "0")))
        stock = int(digits(request.form.get("stock", "0")))
    except (TypeError, ValueError):
        flash("قیمت و موجودی باید عدد صحیح باشند.")
        return redirect(url_for("admin"))

    if not title or price < 0 or stock < 0:
        flash("نام، قیمت یا موجودی نامعتبر است.")
        return redirect(url_for("admin"))

    try:
        uploaded = request.files.get("image")
        app.logger.info("Product create: upload=%s bytes=%s filename_present=%s",
                        bool(uploaded and uploaded.filename), request.content_length,
                        bool(uploaded and uploaded.filename))
        image_data, image_mime = read_product_image(uploaded)
        gallery_uploads = read_gallery_uploads(request.files.getlist("gallery_images"), 5 if image_data else 6)

        product = Product(
            title=title[:160], price=price, stock=stock,
            description=description[:5000],
            image="database-image" if image_data else ""
        )
        db.session.add(product)
        db.session.flush()

        if image_data:
            db.session.add(ProductImage(
                product_id=product.id, data=image_data, mime_type=image_mime
            ))
        for order, (gallery_data, gallery_mime) in enumerate(gallery_uploads):
            db.session.add(ProductGalleryImage(
                product_id=product.id, data=gallery_data,
                mime_type=gallery_mime, sort_order=order
            ))

        db.session.commit()
        app.logger.info("Product saved id=%s image=%s", product.id, bool(image_data))
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc))
        return redirect(url_for("admin"))
    except Exception:
        db.session.rollback()
        app.logger.exception("Product creation failed during upload or database commit")
        flash("ثبت محصول انجام نشد. خطای سرور ثبت شده است؛ لطفاً گزارش Logs را بررسی کنید.")
        return redirect(url_for("admin"))

    flash("محصول با موفقیت اضافه شد.")
    return redirect(url_for("admin"))

@app.route("/admin/product/edit/<int:pid>", methods=["GET", "POST"])
def edit_product(pid):
    if not admin_ok():
        abort(403)
    product = Product.query.get_or_404(pid)
    if request.method == "GET":
        return render_template("edit_product.html", p=product,
                               gallery_images=ProductGalleryImage.query.filter_by(product_id=pid).order_by(ProductGalleryImage.sort_order, ProductGalleryImage.id).all())

    app.logger.info(
        "Admin product edit POST entered: product_id=%s content_type=%s content_length=%s",
        pid, request.mimetype, request.content_length
    )
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    def digits(value):
        return value.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")).replace(",", "").replace("٬", "").strip()
    try:
        price = int(digits(request.form.get("price", "0")))
        stock = int(digits(request.form.get("stock", "0")))
    except (TypeError, ValueError):
        flash("قیمت و موجودی باید عدد صحیح باشند.")
        return redirect(url_for("edit_product", pid=pid))
    if not title or price < 0 or stock < 0:
        flash("نام، قیمت یا موجودی نامعتبر است.")
        return redirect(url_for("edit_product", pid=pid))

    try:
        image_data, image_mime = read_product_image(request.files.get("image"))
        existing_gallery_count = ProductGalleryImage.query.filter_by(product_id=pid).count()
        gallery_uploads = read_gallery_uploads(
            request.files.getlist("gallery_images"),
            max(0, 5 - existing_gallery_count) if (product.image or image_data) else max(0, 6 - existing_gallery_count)
        )
        product.title = title[:160]
        product.price = price
        product.stock = stock
        product.description = description[:5000]
        if image_data:
            stored = ProductImage.query.get(pid)
            if stored:
                stored.data = image_data
                stored.mime_type = image_mime
                stored.updated_at = datetime.utcnow()
            else:
                db.session.add(ProductImage(product_id=pid, data=image_data, mime_type=image_mime))
            product.image = "database-image"
        next_order = existing_gallery_count
        for offset, (gallery_data, gallery_mime) in enumerate(gallery_uploads):
            db.session.add(ProductGalleryImage(
                product_id=pid, data=gallery_data, mime_type=gallery_mime,
                sort_order=next_order + offset
            ))
        db.session.commit()
        app.logger.info("Product edit transaction committed id=%s image_updated=%s", pid, bool(image_data))
    except ValueError as exc:
        db.session.rollback()
        app.logger.warning("Product edit validation rejected id=%s reason=%s", pid, str(exc))
        flash(str(exc))
        return redirect(url_for("edit_product", pid=pid))
    except Exception:
        db.session.rollback()
        app.logger.exception("Product update or image storage failed")
        flash("ویرایش محصول انجام نشد. خطای ذخیره‌سازی در گزارش سرور ثبت شد.")
        return redirect(url_for("edit_product", pid=pid))

    flash("تغییرات محصول با موفقیت ذخیره شد.")
    return redirect(url_for("admin"))

@app.route("/admin/product/gallery/delete/<int:image_id>", methods=["POST"])
def delete_product_gallery_image(image_id):
    if not admin_ok():
        abort(403)
    image = ProductGalleryImage.query.get_or_404(image_id)
    pid = image.product_id
    db.session.delete(image)
    db.session.commit()
    flash("تصویر گالری حذف شد.")
    return redirect(url_for("edit_product", pid=pid))

@app.route("/admin/product/delete/<int:pid>",methods=["POST"])
def delete_product(pid):
    if not admin_ok(): abort(403)
    p=Product.query.get_or_404(pid)
    ProductImage.query.filter_by(product_id=pid).delete()
    db.session.delete(p)
    db.session.commit()
    flash("محصول حذف شد.")
    return redirect(url_for("admin"))

@app.route("/admin/status/<kind>/<int:rid>",methods=["POST"])
def status(kind,rid):
    if not admin_ok(): abort(403)
    if kind=="repair": obj=Repair.query.get_or_404(rid); choices=["ثبت درخواست","در حال بررسی","در حال تعمیر","آماده تحویل","تکمیل‌شده"]
    elif kind=="order": obj=Order.query.get_or_404(rid); choices=["ثبت سفارش","در حال پردازش","ارسال‌شده","تحویل‌شده","لغوشده"]
    else: abort(404)
    new=request.form.get("status")
    if new in choices: obj.status=new; db.session.commit()
    return redirect(url_for("admin"))

@app.route("/admin/payment/<int:oid>",methods=["POST"])
def payment_status(oid):
    if not admin_ok(): abort(403)
    obj=Order.query.get_or_404(oid); new=request.form.get("payment_status")
    if new in ["در انتظار پرداخت","در انتظار تأیید کارت‌به‌کارت","پرداخت تأیید شد","عودت داده شد"]:
        obj.payment_status=new; db.session.commit()
    return redirect(url_for("admin"))


@app.route("/buy-pos")
def buy_pos():
    return render_template("landing.html", products=Product.query.filter(Product.stock>0).all(), page_title="فروش دستگاه کارتخوان | پوزکالا", page_heading="فروش کارتخوان و دستگاه پوز", page_text="برای خرید کارتخوان یا دستگاه پوز، قیمت، مشخصات و موجودی محصولات را در پوزکالا بررسی کنید و پس از ورود به حساب مشتری سفارش خود را ثبت کنید.")

@app.route("/mobile-pos")
def mobile_pos():
    return render_template("landing.html", products=Product.query.filter(Product.stock>0).all(), page_title="فروش کارتخوان سیار | پوزکالا", page_heading="فروش کارتخوان سیار", page_text="مشاهده کارتخوان‌های سیار موجود، بررسی مشخصات و قیمت و انتخاب دستگاه مناسب از محصولات پوزکالا.")

@app.route("/compare")
def compare():
    return render_template("simple.html", page_title="مقایسه کارتخوان‌ها | پوزکالا", heading="مقایسه کارتخوان‌ها", content="مقایسه دستگاه‌ها بر اساس مشخصات درج‌شده در صفحه محصولات انجام دهید.", products=Product.query.filter(Product.stock>0).all())

@app.route("/guide")
def guide():
    return render_template("simple.html", page_title="راهنمای خرید کارتخوان | پوزکالا", heading="راهنمای خرید کارتخوان", content="راهنمای خرید کارتخوان: هنگام انتخاب دستگاه کارتخوان یا پوز، نوع استفاده، روش ارتباط (سیم‌کارت، شبکه یا وای‌فای در صورت پشتیبانی)، شرایط ارائه خدمات، هزینه‌ها، پشتیبانی و سازگاری دستگاه با نیاز کسب‌وکار را بررسی کنید. قیمت و مشخصات هر محصول را در صفحه همان محصول ببینید و پیش از سفارش، شرایط را با فروشنده هماهنگ کنید. برای مشاهده دستگاه‌ها به صفحه خرید کارتخوان و کارتخوان سیار پوزکالا مراجعه کنید.")

@app.route("/about")
def about():
    return render_template("simple.html", page_title="درباره پوزکالا", heading="درباره پوزکالا", content="پوزکالا بستری برای مشاهده و سفارش دستگاه‌های کارتخوان، بررسی قیمت و مشخصات محصولات و ثبت درخواست خدمات تعمیر کارتخوان است. اطلاعات محصولات و خدمات از صفحات مربوط در سایت قابل بررسی است.")

@app.route("/contact")
def contact():
    return render_template("simple.html", page_title="تماس با پوزکالا", heading="تماس با پوزکالا", content="برای ارتباط با پوزکالا از شماره تماس و لینک شبکه اجتماعی درج‌شده در پایین سایت استفاده کنید.")


@app.route("/feeds/products.xml")
def products_feed():
    """Public product export in a common Google Merchant RSS shape."""
    from xml.etree.ElementTree import Element, SubElement, tostring
    from flask import Response
    root = Element("rss", {"version": "2.0", "xmlns:g": "http://base.google.com/ns/1.0"})
    channel = SubElement(root, "channel")
    SubElement(channel, "title").text = "پوزکالا"
    SubElement(channel, "link").text = "https://www.pozzkala.ir/"
    SubElement(channel, "description").text = "محصولات موجود پوزکالا"
    for p in Product.query.filter(Product.stock > 0).order_by(Product.id.asc()).all():
        item = SubElement(channel, "item")
        SubElement(item, "{http://base.google.com/ns/1.0}id").text = str(p.id)
        SubElement(item, "{http://base.google.com/ns/1.0}title").text = p.title
        SubElement(item, "{http://base.google.com/ns/1.0}description").text = (p.description or p.title)[:5000]
        SubElement(item, "{http://base.google.com/ns/1.0}link").text = f"https://www.pozzkala.ir/product/{p.id}"
        SubElement(item, "{http://base.google.com/ns/1.0}image_link").text = f"https://www.pozzkala.ir/product-image/{p.id}" if p.image else ""
        SubElement(item, "{http://base.google.com/ns/1.0}availability").text = "in_stock"
        SubElement(item, "{http://base.google.com/ns/1.0}price").text = f"{p.price * 10} IRR"
        SubElement(item, "{http://base.google.com/ns/1.0}condition").text = "new"
    payload = tostring(root, encoding="utf-8", xml_declaration=True)
    return Response(payload, mimetype="application/rss+xml; charset=utf-8")

@app.route("/robots.txt", methods=["GET", "HEAD"])
def robots():
    # One unambiguous policy applies to Googlebot and all other compliant bots.
    # Public storefront pages remain crawlable; private and transactional paths
    # are excluded. A robots rule is not an access-control mechanism.
    # Give Googlebot an explicit, unambiguous group. A specific user-agent
    # group takes precedence over the wildcard group in robots.txt parsing.
    # Both groups intentionally allow the public sitemap and storefront.
    private_rules = (
        "Disallow: /admin\n"
        "Disallow: /cart\n"
        "Disallow: /checkout\n"
        "Disallow: /track\n"
        "Disallow: /order\n"
        "Disallow: /account\n"
        "Disallow: /login\n"
        "Disallow: /register\n"
        "Disallow: /portal\n"
    )
    policy = (
        "User-agent: Googlebot\n"
        "Allow: /\n"
        "Allow: /sitemap.xml\n"
        + private_rules + "\n"
        + "User-agent: Google-InspectionTool\n"
        "Allow: /\n"
        "Allow: /sitemap.xml\n"
        + private_rules + "\n"
        + "User-agent: *\n"
        + "Allow: /\n"
        + "Allow: /sitemap.xml\n"
        + private_rules
        + "\nSitemap: https://www.pozzkala.ir/sitemap.xml\n"
    )
    app.logger.info("Crawler policy served path=/robots.txt status=200")
    response = Response(policy, status=200, content_type="text/plain; charset=utf-8")
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    response.headers["CDN-Cache-Control"] = "no-store"
    response.headers["Surrogate-Control"] = "no-store"
    return response
@app.route("/sitemap.xml", methods=["GET", "HEAD"])
def sitemap():
    """Serve a deterministic, public XML sitemap without depending on sessions.

    If the product database is temporarily unavailable, still return a valid
    sitemap for public static pages and log the degraded response. This keeps
    transient database failures from turning the crawler endpoint into HTTP 500.
    """
    from xml.etree.ElementTree import Element, SubElement, tostring

    origin = "https://www.pozzkala.ir"
    # /repairs requires a customer login and redirects anonymous visitors; it
    # must not be advertised as an indexable public landing page.
    public_paths = ("/", "/buy-pos", "/mobile-pos", "/compare", "/guide", "/about", "/contact")
    urls = [origin + path for path in public_paths]
    products_loaded = False
    try:
        product_ids = db.session.query(Product.id).order_by(Product.id.asc()).all()
        urls.extend(f"{origin}/product/{row[0]}" for row in product_ids)
        products_loaded = True
    except Exception:
        app.logger.exception("Sitemap product lookup failed; serving static public URLs only")
        try:
            db.session.rollback()
        except Exception:
            app.logger.exception("Sitemap database session rollback also failed")

    # Build XML with the standard library instead of relying on a template or
    # request/session context. ElementTree safely escapes all text and URLs.
    namespace = "http://www.sitemaps.org/schemas/sitemap/0.9"
    root = Element("{%s}urlset" % namespace)
    for loc in urls:
        node = SubElement(root, "{%s}url" % namespace)
        SubElement(node, "{%s}loc" % namespace).text = loc
    payload = tostring(root, encoding="utf-8", xml_declaration=True)
    response = Response(payload, status=200, content_type="application/xml; charset=utf-8")
    # Cache normal responses briefly; do not cache a degraded sitemap that
    # temporarily omits product URLs.
    if products_loaded:
        response.headers["Cache-Control"] = "public, max-age=300, s-maxage=300"
    else:
        response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers.pop("Pragma", None)
    response.headers.pop("Expires", None)
    response.headers.pop("CDN-Cache-Control", None)
    response.headers.pop("Surrogate-Control", None)
    response.vary.discard("Cookie")
    app.logger.info(
        "Sitemap served status=200 urls=%d products_loaded=%s method=%s user_agent=%s",
        len(urls), products_loaded, request.method,
        (request.headers.get("User-Agent", "")[:160]).replace("\n", " ").replace("\r", " ")
    )
    return response

@app.errorhandler(413)
def upload_too_large(e):
    app.logger.warning(
        "Rejected oversized request: path=%s content_length=%r",
        request.path, request.content_length
    )
    if admin_ok():
        flash("حجم درخواست ارسالی بیش از حد مجاز است. حداکثر حجم تصویر ۱۰ مگابایت است.")
        return redirect(url_for("admin")), 303
    return render_template("error.html", code=413), 413

@app.errorhandler(400)
def bad_request(e):
    app.logger.warning("Bad request: path=%s description=%s", request.path, getattr(e, "description", ""))
    return render_template("error.html", code=400), 400
@app.errorhandler(403)
def forbidden(e): return render_template("error.html",code=403),403
@app.errorhandler(404)
def notfound(e): return render_template("error.html",code=404),404
@app.errorhandler(500)
def internal(e): db.session.rollback(); return render_template("error.html",code=500),500

# Configuration warnings are deliberately non-fatal for backwards compatibility.
# Production owners can migrate ADMIN_PASSWORD to ADMIN_PASSWORD_HASH without
# changing customer records or the existing administrator account.
if env_bool("RENDER"):
    if len(secret or "") < 32:
        app.logger.warning("SECRET_KEY should contain at least 32 random characters; rotate it carefully during a maintenance window")
    admin_hash_setting = os.environ.get("ADMIN_PASSWORD_HASH", "").strip()
    admin_plain_setting = os.environ.get("ADMIN_PASSWORD", "")
    if not admin_hash_setting and len(admin_plain_setting) < 16:
        app.logger.warning("ADMIN_PASSWORD is shorter than the recommended 16 characters")

with app.app_context():
    db.create_all()
    # Additive migration for databases created by the earlier version.
    from sqlalchemy import inspect, text
    rcols={c["name"] for c in inspect(db.engine).get_columns("repair")}
    if "tracking_code" not in rcols: db.session.execute(text("ALTER TABLE repair ADD COLUMN tracking_code VARCHAR(24)"))
    if "customer_id" not in rcols: db.session.execute(text("ALTER TABLE repair ADD COLUMN customer_id INTEGER"))
    cols={c["name"] for c in inspect(db.engine).get_columns("order")}
    additions={"tracking_code":"VARCHAR(24)","payment_method":"VARCHAR(30) DEFAULT 'coordination'","payment_status":"VARCHAR(40) DEFAULT 'در انتظار پرداخت'","total":"INTEGER DEFAULT 0","customer_id":"INTEGER"}
    for name, definition in additions.items():
        if name not in cols: db.session.execute(text(f'ALTER TABLE "order" ADD COLUMN {name} {definition}'))
    db.session.commit()
    # Backfill tracking codes for legacy records and attach records to a customer
    # only when the phone number matches exactly one registered account.
    customers_by_phone={}
    for c in Customer.query.all():
        customers_by_phone.setdefault(c.phone, []).append(c)
    for obj in Order.query.filter((Order.tracking_code == None) | (Order.customer_id == None)).all():
        if not obj.tracking_code: obj.tracking_code=make_tracking_code()
        matches=customers_by_phone.get(obj.phone, [])
        if obj.customer_id is None and len(matches)==1: obj.customer_id=matches[0].id
    for obj in Repair.query.filter((Repair.tracking_code == None) | (Repair.customer_id == None)).all():
        if not obj.tracking_code: obj.tracking_code=make_tracking_code()
        matches=customers_by_phone.get(obj.phone, [])
        if obj.customer_id is None and len(matches)==1: obj.customer_id=matches[0].id
    db.session.commit()

if __name__=="__main__": app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)))
