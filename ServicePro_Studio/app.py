import os
from flask import Flask, render_template, request, redirect, url_for, abort, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import URL, func, text
from catalog import CATALOG, SERVICES
from extras import TECHNICIANS, PARTS, advise
from decimal import Decimal, InvalidOperation
import secrets
from ai_chat import respond, AIError
app=Flask(__name__)
app.secret_key=os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config['SQLALCHEMY_DATABASE_URI']=URL.create('postgresql+psycopg',username=os.getenv('DB_USER','postgres'),password=os.getenv('DB_PASSWORD',''),host='localhost',port=5432,database=os.getenv('DB_NAME','servicepro_python'))
db=SQLAlchemy(app)
class DemoSeed(db.Model):
 key=db.Column(db.String(80),primary_key=True)
class ChatMessage(db.Model):
 id=db.Column(db.Integer,primary_key=True)
 chat_id=db.Column(db.String(64),nullable=False,index=True)
 role=db.Column(db.String(12),nullable=False)
 content=db.Column(db.Text,nullable=False)
 created=db.Column(db.DateTime,server_default=func.now())
class Customer(db.Model):
 id=db.Column(db.Integer,primary_key=True)
 name=db.Column(db.String(120),nullable=False)
 phone=db.Column(db.String(40),nullable=False)
class Technician(db.Model):
 id=db.Column(db.Integer,primary_key=True)
 name=db.Column(db.String(120),nullable=False)
 specialty=db.Column(db.String(120),nullable=False)
class Part(db.Model):
 id=db.Column(db.Integer,primary_key=True)
 name=db.Column(db.String(120),nullable=False)
 quantity=db.Column(db.Integer,nullable=False)
 price=db.Column(db.Numeric(12,2),nullable=False)
class Order(db.Model):
 id=db.Column(db.Integer,primary_key=True)
 customer_id=db.Column(db.Integer,db.ForeignKey('customer.id'),nullable=False)
 technician_id=db.Column(db.Integer,db.ForeignKey('technician.id'),nullable=True)
 customer=db.relationship(Customer)
 technician=db.relationship(Technician)
 device=db.Column(db.String(120),nullable=False)
 problem=db.Column(db.String(300),nullable=False)
 status=db.Column(db.String(40),nullable=False,default='Қабылданды')
 cost=db.Column(db.Numeric(12,2),nullable=False,default=0)
 paid=db.Column(db.Numeric(12,2),nullable=False,default=0)
 device_type=db.Column(db.String(40))
 brand=db.Column(db.String(80))
 model=db.Column(db.String(120))
 diagnosis=db.Column(db.Numeric(12,2),nullable=False,default=0)
 repair=db.Column(db.Numeric(12,2),nullable=False,default=0)
 parts_cost=db.Column(db.Numeric(12,2),nullable=False,default=0)
 service=db.Column(db.String(120))
 created=db.Column(db.DateTime,server_default=func.now())
class OrderPart(db.Model):
 id=db.Column(db.Integer,primary_key=True)
 order_id=db.Column(db.Integer,db.ForeignKey('order.id'),nullable=False)
 part_id=db.Column(db.Integer,db.ForeignKey('part.id'),nullable=False)
 name=db.Column(db.String(120),nullable=False)
 quantity=db.Column(db.Integer,nullable=False)
 price=db.Column(db.Numeric(12,2),nullable=False)
 order=db.relationship(Order,backref='used_parts')
statuses=['Қабылданды','Диагностика','Жөнделуде','Дайын','Берілді']
nav={'dashboard':'Шолу','orders':'Тапсырыстар','customers':'Клиенттер','technicians':'Мамандар','parts':'Қойма','finance':'Қаржы','catalog':'Каталог','assistant':'Ақылды көмекші'}
@app.before_request
def csrf():
 if 'csrf' not in session: session['csrf']=secrets.token_hex(24)
 if request.method=='POST' and not secrets.compare_digest(request.form.get('csrf',''),session['csrf']): abort(400)
@app.get('/')
@app.get('/page/<page>')
def home(page='dashboard'):
 if page not in nav: abort(404)
 orders=Order.query.order_by(Order.id.desc()).all()
 q=request.args.get('q','').casefold()
 filtered=[o for o in orders if q in f'{o.id} {o.device} {o.customer.name} {o.status}'.casefold()]
 return render_template('index.html',page=page,nav=nav,orders=filtered,customers=Customer.query.order_by(Customer.id.desc()).all(),technicians=Technician.query.all(),parts=Part.query.all(),statuses=statuses,total=len(orders),counts=[sum(o.status==s for o in orders) for s in statuses],revenue=sum(o.paid for o in orders),balance=sum(o.cost-o.paid for o in orders),q=q,catalog=CATALOG,services=SERVICES,low_stock=sum(p.quantity<=5 for p in Part.query.all()),stock_value=sum(p.quantity*p.price for p in Part.query.all()),workloads={t.id:sum(o.technician_id==t.id and o.status not in statuses[3:] for o in orders) for t in Technician.query.all()},advice=advise(request.args.get("problem", "")[:300],SERVICES) if request.args.get("problem", "").strip() else [])
def field(name,maxlen=120):
 v=request.form.get(name,'').strip()
 if not v or len(v)>maxlen: raise ValueError('Міндетті өрістерді дұрыс толтырыңыз.')
 return v
def money(name):
 v=Decimal(request.form.get(name,'0'))
 if not v.is_finite() or v<0 or v>9999999999 or v.as_tuple().exponent < -2: raise ValueError('Соманы дұрыс енгізіңіз.')
 return v
@app.post('/save/<kind>')
def save(kind):
 try:
  if kind=='customers': obj=Customer(name=field('name'),phone=field('phone',40))
  elif kind=='technicians': obj=Technician(name=field('name'),specialty=field('specialty'))
  elif kind=='parts':
   qty=int(request.form['quantity'])
   if not 0<=qty<=1000000: raise ValueError('Саны қате.')
   obj=Part(name=field('name'),quantity=qty,price=money('price'))
  elif kind=='orders':
   c=db.session.get(Customer,int(request.form['customer_id'])); t=request.form.get('technician_id'); tech=db.session.get(Technician,int(t)) if t else None
   if not c or (t and not tech): raise ValueError('Клиент немесе маман табылмады.')
   dtype=field('device_type'); brand=field('brand'); model=field('model'); service=field('service')
   if model not in CATALOG.get(dtype,{}).get(brand,[]) or service not in SERVICES: raise ValueError('Каталогтан таңдаңыз.')
   diagnosis=money('diagnosis'); repair=money('repair'); paid=money('paid'); parts_cost=Decimal(0)
   ids=request.form.getlist('part_id'); quantities=request.form.getlist('part_qty'); selected={}
   if len(ids)!=len(quantities): raise ValueError('Бөлшектер қате.')
   for pid,qty in zip(ids,quantities):
    if not pid: continue
    n=int(qty)
    if n<1: raise ValueError('Бөлшек саны кемінде 1 болуы керек.')
    selected[int(pid)]=selected.get(int(pid),0)+n
   obj=Order(customer=c,technician=tech,device=f'{brand} {model}',device_type=dtype,brand=brand,model=model,service=service,problem=field('problem',300),diagnosis=diagnosis,repair=repair,paid=paid,status=statuses[0])
   for pid,n in sorted(selected.items()):
    part=db.session.get(Part,pid,with_for_update=True)
    if not part or n>part.quantity: raise ValueError('Қоймада бөлшек жеткіліксіз.')
    part.quantity-=n; parts_cost+=part.price*n
    db.session.add(OrderPart(order=obj,part_id=pid,name=part.name,quantity=n,price=part.price))
   obj.parts_cost=parts_cost; obj.cost=diagnosis+repair+parts_cost
   if obj.cost>9999999999 or paid>obj.cost: raise ValueError('Жалпы баға немесе төлем қате.')
  else: abort(404)
  db.session.add(obj); db.session.commit()
 except (ValueError,InvalidOperation,KeyError) as e:
  db.session.rollback(); return render_template('error.html',message=str(e)),400
 return redirect(url_for('home',page=kind))
@app.post('/order/<int:id>')
def update(id):
 o=db.get_or_404(Order,id)
 try:
  s=field('status'); paid=money('paid')
  if s not in statuses or paid>o.cost: raise ValueError('Мәртебе немесе төлем сомасы қате.')
  o.status=s; o.paid=paid; db.session.commit()
 except (ValueError,InvalidOperation) as e:
  db.session.rollback(); return render_template('error.html',message=str(e)),400
 return redirect(url_for('home',page='orders'))
@app.post('/stock/<int:id>')
def stock(id):
 try:
  qty=int(request.form['quantity']); price=money('price')
  if not 0<=qty<=1000000: raise ValueError('Саны қате.')
  p=db.session.get(Part,id,with_for_update=True)
  if not p: abort(404)
  p.quantity=qty; p.price=price; db.session.commit()
 except (ValueError,InvalidOperation,KeyError) as e:
  db.session.rollback(); return render_template('error.html',message=str(e)),400
 return redirect(url_for('home',page='parts'))
@app.route('/assistant/chat',methods=['GET','POST'])
def chat():
 if 'chat_id' not in session: session['chat_id']=secrets.token_hex(24)
 cid=session['chat_id']
 if request.method=='GET':
  return jsonify([{'role':m.role,'content':m.content} for m in ChatMessage.query.filter_by(chat_id=cid).order_by(ChatMessage.id).all()])
 if request.form.get('reset')=='1':
  session['chat_id']=secrets.token_hex(24); return jsonify(ok=True)
 message=request.form.get('message','').strip()
 if not message or len(message)>2000: return jsonify(error='Мәтін 1–2000 таңба болуы керек.'),400
 dtype=request.form.get('device_type',''); brand=request.form.get('brand',''); model=request.form.get('model','')
 if model not in CATALOG.get(dtype,{}).get(brand,[]): return jsonify(error='Құрылғыны каталогтан таңдаңыз.'),400
 rows=ChatMessage.query.filter_by(chat_id=cid).order_by(ChatMessage.id.desc()).limit(16).all()
 history=[{'role':m.role,'content':m.content} for m in reversed(rows)]+[{'role':'user','content':message}]
 try:
  answer=respond(history,{'type':dtype,'brand':brand,'model':model},SERVICES,[{'name':p.name,'quantity':p.quantity,'price':str(p.price)} for p in Part.query.all()])
 except AIError as e:
  return jsonify(error=str(e)),503
 except Exception:
  return jsonify(error='ИИ қызметінде күтпеген қате.'),503
 db.session.add_all([ChatMessage(chat_id=cid,role='user',content=message),ChatMessage(chat_id=cid,role='assistant',content=answer)])
 db.session.commit(); return jsonify(answer=answer)
@app.get('/api/orders')
def api():
 return jsonify([dict(id=o.id,device=o.device,status=o.status,cost=str(o.cost)) for o in Order.query.all()])
def initialize():
 with app.app_context():
  db.create_all()
  with db.engine.begin() as conn:
   for name,definition in {'device_type':'VARCHAR(40)','brand':'VARCHAR(80)','model':'VARCHAR(120)','service':'VARCHAR(120)','diagnosis':'NUMERIC(12,2) NOT NULL DEFAULT 0','repair':'NUMERIC(12,2) NOT NULL DEFAULT 0','parts_cost':'NUMERIC(12,2) NOT NULL DEFAULT 0'}.items():
    conn.execute(text(f'ALTER TABLE "order" ADD COLUMN IF NOT EXISTS {name} {definition}'))
  if not db.session.get(DemoSeed,'ultimate-demo-v1'):
   for name,specialty in TECHNICIANS:
    if not Technician.query.filter_by(name=name).first(): db.session.add(Technician(name=name,specialty=specialty))
   for name,quantity,price in PARTS:
    if not Part.query.filter_by(name=name).first(): db.session.add(Part(name=name,quantity=quantity,price=price))
   db.session.add(DemoSeed(key='ultimate-demo-v1')); db.session.commit()
if __name__=='__main__':
 initialize()
 app.run(host='127.0.0.1',port=5000,debug=False)
