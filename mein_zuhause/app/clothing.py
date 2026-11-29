from fastapi import Request, Form, HTTPException
from fastapi.responses import HTMLResponse
from collections import defaultdict

STATES=('Vorrat','Aktuell','Verkaufen','Archiv')
FIELDS=('title','description','defects','size','color','condition','manufacturer','season')
def install_clothing(app,db,require,writer,safe_post,render,go,now):
 with db() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS clothing_categories(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL);
  CREATE TABLE IF NOT EXISTS clothing_items(id INTEGER PRIMARY KEY,title TEXT NOT NULL,description TEXT,defects TEXT,size TEXT,color TEXT,condition TEXT,manufacturer TEXT,season TEXT,quantity INTEGER NOT NULL CHECK(quantity>0),category_id INTEGER REFERENCES clothing_categories(id) ON DELETE SET NULL,place_id INTEGER REFERENCES storage_places(id) ON DELETE SET NULL,box_id INTEGER REFERENCES storage_boxes(id) ON DELETE SET NULL,state TEXT NOT NULL,previous_state TEXT NOT NULL DEFAULT 'Vorrat',updated TEXT NOT NULL);''')
 def check(req):writer(req);safe_post(req)
 @app.get('/clothing',response_class=HTMLResponse)
 def page(req:Request,state:str='Vorrat',category:int=0,size:str='',q:str='',sort:str='size',edit:int=0):
  require(req)
  if state not in (*STATES,'Alle'):state='Vorrat'
  with db() as c:
   cats=c.execute('SELECT * FROM clothing_categories ORDER BY name').fetchall();places=c.execute('SELECT * FROM storage_places ORDER BY name').fetchall();boxes=c.execute('SELECT * FROM storage_boxes ORDER BY number').fetchall()
   rows=c.execute('SELECT i.*,a.name category,p.name place,b.number box FROM clothing_items i LEFT JOIN clothing_categories a ON a.id=i.category_id LEFT JOIN storage_places p ON p.id=i.place_id LEFT JOIN storage_boxes b ON b.id=i.box_id').fetchall()
  summary=defaultdict(lambda:defaultdict(int))
  for r in rows:
   if r['state']=='Vorrat':summary[r['size'] or '-'][r['category'] or 'Ohne Kategorie']+=r['quantity']
  items=[r for r in rows if (state=='Alle' or r['state']==state) and (not category or r['category_id']==category) and (not size or r['size']==size) and (not q or q.casefold() in ' '.join(str(v or '') for v in r).casefold())]
  key=sort.lstrip('-');key=key if key in (*FIELDS,'category','quantity','place','box','state') else 'size'
  items.sort(key=lambda r:r[key] if key=='quantity' else str(r[key] or '').casefold(),reverse=sort.startswith('-'))
  return render(req,'clothing.html',items=items,cats=cats,places=places,boxes=boxes,states=STATES,state=state,category=category,size=size,q=q,sort=sort,summary=dict(summary),sizes=sorted({r['size'] for r in rows if r['size']}),editing=next((r for r in rows if r['id']==edit),None))
 @app.post('/clothing/save')
 async def save(req:Request):
  check(req);f=await req.form();id=int(f.get('id',0));qty=int(f.get('quantity',1));state=f.get('state','Vorrat')
  if qty<1 or not str(f.get('title','')).strip() or state not in STATES:raise HTTPException(400,'Eingaben prüfen')
  vals=[str(f.get(k,'')).strip()[:4000] for k in FIELDS]+[qty]+[int(f.get(k,0) or 0) or None for k in ('category_id','place_id','box_id')]
  with db() as c:
   if vals[-1]:
    box=c.execute('SELECT place_id FROM storage_boxes WHERE id=?',(vals[-1],)).fetchone()
    if not box:raise HTTPException(400,'Kiste fehlt')
    vals[-2]=box['place_id']
   cols=(*FIELDS,'quantity','category_id','place_id','box_id')
   if id:c.execute('UPDATE clothing_items SET '+','.join(k+'=?' for k in cols)+',updated=? WHERE id=?',(*vals,now(),id))
   else:c.execute('INSERT INTO clothing_items('+','.join(cols)+',state,updated) VALUES ('+','.join('?' for _ in range(len(cols)+2))+')',(*vals,state,now()))
  return go('/clothing?state='+state)
 @app.post('/clothing/category')
 def cat(req:Request,id:int=Form(0),name:str=Form(''),action:str=Form('save')):
  check(req)
  with db() as c:
   if action=='delete':c.execute('DELETE FROM clothing_categories WHERE id=?',(id,))
   elif name.strip():
    if id:c.execute('UPDATE OR IGNORE clothing_categories SET name=? WHERE id=?',(name.strip(),id))
    else:c.execute('INSERT OR IGNORE INTO clothing_categories(name) VALUES (?)',(name.strip(),))
  return go('/clothing')
 @app.post('/clothing/move')
 async def move(req:Request):
  check(req);f=await req.form();target=f.get('target');ids=list(dict.fromkeys(f.getlist('ids')));back=f.get('back','Vorrat')
  if target not in (*STATES,'restore','delete') or not ids:raise HTTPException(400,'Auswahl prüfen')
  with db() as c:
   c.execute('BEGIN IMMEDIATE')
   for id in ids:
    r=c.execute('SELECT * FROM clothing_items WHERE id=?',(int(id),)).fetchone()
    if not r:raise HTTPException(404)
    qty=int(f.get('qty_'+id) or r['quantity'])
    if not 1<=qty<=r['quantity']:raise HTTPException(400,'Stückzahl prüfen')
    dest=r['previous_state'] if target=='restore' else target
    if target=='restore' and r['state']!='Archiv':continue
    if dest==r['state']:continue
    if target=='delete':
     if qty==r['quantity']:c.execute('DELETE FROM clothing_items WHERE id=?',(id,))
     else:c.execute('UPDATE clothing_items SET quantity=quantity-? WHERE id=?',(qty,id))
     continue
    prev=r['state'] if dest=='Archiv' else r['previous_state']
    if qty==r['quantity']:c.execute('UPDATE clothing_items SET state=?,previous_state=?,updated=? WHERE id=?',(dest,prev,now(),id))
    else:
     c.execute('UPDATE clothing_items SET quantity=quantity-?,updated=? WHERE id=?',(qty,now(),id));cols=(*FIELDS,'category_id','place_id','box_id');c.execute('INSERT INTO clothing_items('+','.join(cols)+',quantity,state,previous_state,updated) VALUES ('+','.join('?' for _ in range(len(cols)+4))+')',(*(r[k] for k in cols),qty,dest,prev,now()))
  return go('/clothing?state='+ (back if back in (*STATES,'Alle') else 'Vorrat'))
