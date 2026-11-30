import os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
app=Flask(__name__)
app.config['SECRET_KEY']=os.environ.get('SECRET_KEY','dev-change-this')
app.config['SQLALCHEMY_DATABASE_URI']=os.environ.get('DATABASE_URL','sqlite:///pozkala.db').replace('postgres://','postgresql://')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS']=False
db=SQLAlchemy(app)
class User(db.Model):
 id=db.Column(db.Integer,primary_key=True); username=db.Column(db.String(80),unique=True,nullable=False); password=db.Column(db.String(255),nullable=False); role=db.Column(db.String(20),default='customer')
class Product(db.Model):
 id=db.Column(db.Integer,primary_key=True); title=db.Column(db.String(160),nullable=False); price=db.Column(db.Integer,nullable=False); stock=db.Column(db.Integer,default=0); description=db.Column(db.Text,default='')
class Repair(db.Model):
 id=db.Column(db.Integer,primary_key=True); user_id=db.Column(db.Integer,db.ForeignKey('user.id')); model=db.Column(db.String(160),nullable=False); problem=db.Column(db.Text,nullable=False); status=db.Column(db.String(80),default='ثبت درخواست'); created=db.Column(db.DateTime,default=datetime.utcnow)
@app.route('/')
def home(): return render_template('home.html',products=Product.query.all())
@app.route('/services',methods=['GET','POST'])
def services():
 if request.method=='POST':
  if 'user' not in session: flash('برای ثبت درخواست، ابتدا وارد حساب شوید.'); return redirect(url_for('login'))
  model=request.form.get('model','').strip(); problem=request.form.get('problem','').strip()
  if model and problem:
   db.session.add(Repair(user_id=session['uid'],model=model,problem=problem));db.session.commit();flash('درخواست تعمیر ثبت شد.')
  else: flash('مدل دستگاه و شرح مشکل را وارد کنید.')
  return redirect(url_for('services'))
 return render_template('services.html')
@app.route('/register',methods=['GET','POST'])
def register():
 if request.method=='POST':
  u=request.form.get('username','').strip();p=request.form.get('password','')
  if len(u)<3 or len(p)<8: flash('نام کاربری حداقل ۳ و رمز حداقل ۸ کاراکتر باشد.')
  elif User.query.filter_by(username=u).first(): flash('این نام کاربری قبلاً ثبت شده است.')
  else: db.session.add(User(username=u,password=generate_password_hash(p)));db.session.commit();flash('ثبت نام انجام شد.');return redirect(url_for('login'))
 return render_template('auth.html',kind='register')
@app.route('/login',methods=['GET','POST'])
def login():
 if request.method=='POST':
  u=User.query.filter_by(username=request.form.get('username','')).first()
  if u and check_password_hash(u.password,request.form.get('password','')): session.update(user=u.username,uid=u.id,role=u.role);return redirect(url_for('account'))
  flash('اطلاعات ورود صحیح نیست.')
 return render_template('auth.html',kind='login')
@app.route('/logout')
def logout(): session.clear();return redirect(url_for('home'))
@app.route('/account')
def account():
 if 'user' not in session: return redirect(url_for('login'))
 repairs=Repair.query.filter_by(user_id=session['uid']).order_by(Repair.created.desc()).all()
 return render_template('account.html',repairs=repairs)
@app.route('/admin')
def admin():
 if session.get('role')!='admin': return redirect(url_for('login'))
 return render_template('admin.html',products=Product.query.all(),repairs=Repair.query.all())
@app.route('/admin/product',methods=['POST'])
def admin_product():
 if session.get('role')!='admin':return redirect(url_for('login'))
 t=request.form.get('title','').strip()
 if t:
  db.session.add(Product(title=t,price=max(0,int(request.form.get('price',0))),stock=max(0,int(request.form.get('stock',0))),description=request.form.get('description','')));db.session.commit()
 return redirect(url_for('admin'))
@app.route('/admin/repair/<int:rid>',methods=['POST'])
def repair_status(rid):
 if session.get('role')!='admin':return redirect(url_for('login'))
 r=Repair.query.get_or_404(rid);r.status=request.form.get('status','ثبت درخواست');db.session.commit();return redirect(url_for('admin'))
@app.route('/setup-admin',methods=['GET','POST'])
def setup_admin():
 if os.environ.get('ALLOW_ADMIN_SETUP')!='1':return 'Setup disabled',403
 if request.method=='POST':
  u=request.form.get('username','').strip();p=request.form.get('password','')
  if len(u)>=3 and len(p)>=12 and not User.query.filter_by(role='admin').first():
   db.session.add(User(username=u,password=generate_password_hash(p),role='admin'));db.session.commit();return 'Admin created. Disable ALLOW_ADMIN_SETUP.'
  return 'Invalid or admin already exists',400
 return '<form method=post><input name=username placeholder=username><input name=password type=password placeholder=password><button>Create admin</button></form>'
@app.cli.command('init-db')
def init_db(): db.create_all();print('Tables initialized')
if __name__=='__main__':
 with app.app_context(): db.create_all()
 app.run()
