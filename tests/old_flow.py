import os, sys, tempfile, re
d=tempfile.mkdtemp(); os.environ.update(DB_PATH=d+'/t.db', BOT_TOKEN='x')
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); import app as A
from pathlib import Path
A.PHOTOS=Path(d)/'ph'
sent=[]
def fake(m,**k):
    sent.append((m,k)); return {'file_path':'p.jpg'} if m=='getFile' else {'ok':1}
A.tg=fake
class R: content=b'jpg'; 
R.raise_for_status=lambda s:None
A.requests.get=lambda *a,**k:R()
A.init(); c=A.app.test_client(); T={'csrf':A.CSRF}
def post(u,**k): return c.post(u,data={**T,**k},base_url='http://127.0.0.1')
def get(u): return c.get(u,base_url='http://127.0.0.1')
def msg(chat,**k): A.on_message({'chat':{'id':chat,'type':'private'},'from':{'username':'ravi'},**k})
def tap(chat,data): A.on_button({'id':'1','data':data,'message':{'chat':{'id':chat}}})
def row(i=1): return A.q('select * from reqs where id=?',(i,),one=True)
assert post('/engineers',name='Ravi',tower='Tower B').status_code==302
code=A.q('select code from engineers',one=True)['code']
msg(7,text='/start '+code); msg(8,text='/start '+code)
assert A.q('select chat_id from engineers',one=True)['chat_id']==7, 'link single use'
f=dict(engineer='1',milestone='7th slab',photo_must='slab',flats='24',amount='1.9 cr',reply_by=(A.today()).isoformat())
assert post('/ask',**f).status_code==302
assert b'already an open' in post('/ask',**f).data
tap(8,'done:1'); assert A.q('select step from engineers',one=True)['step'] is None, 'stranger blocked'
tap(7,'done:1'); msg(7,text='done'); assert row()['status']=='asked', 'photo mandatory'
msg(7,photo=[{'file_id':'a'}]); msg(7,text='B 7th slab cast'); assert row()['status']=='review'
assert b'Did you call' in get('/review/1').data
assert post('/review/1',action='back',called='no',reason='tower not visible',reply_by=A.today().isoformat()).status_code==302
assert row()['status']=='asked' and row()['first_called']=='no'
tap(7,'notyet:1'); msg(7,text='half'); msg(7,text='nonsense'); msg(7,text=A.today().strftime('%d %b'))
assert row()['kind']=='Not yet' and row()['work_date']==A.today().isoformat(), dict(row())
assert post('/review/1',action='again',called='yes',reply_by=A.today().isoformat()).status_code==302
assert row()['first_called']=='no', 'only first reply counts'
tap(7,'blocked:1'); msg(7,text='no steel'); post('/review/1',action='again',called='no',reply_by=A.today().isoformat())
tap(7,'done:1'); msg(7,photo=[{'file_id':'a'}]); msg(7,text='cast'); post('/review/1',action='accept',called='no')
assert row()['status']=='accepted'; post('/demand/1'); assert row()['demand_at']
h=get('/').data; assert b'Demand raised' in h and b'1 of 1' in h
assert c.post('/demand/1',data={},base_url='http://127.0.0.1').status_code==403
assert c.get('/',base_url='http://evil.test').status_code==403
for u in ('/engineers','/ask'): assert get(u).status_code==200
print('ALL PASS', len(sent),'messages')
