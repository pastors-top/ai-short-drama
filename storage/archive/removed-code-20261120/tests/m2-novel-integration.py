import json, urllib.request, urllib.error, concurrent.futures, uuid
base='http://127.0.0.1:28083/api/v1'
def req(path, data=None):
 try:
  r=urllib.request.urlopen(urllib.request.Request(base+path, data=None if data is None else json.dumps(data).encode(), headers={'Content-Type':'application/json','Idempotency-Key':str(uuid.uuid4()),'Authorization':'Bearer m2-isolated-test-token-1234567890123456789'},method='GET' if data is None else 'POST'))
  return r.status,json.loads(r.read() or b'null')
 except urllib.error.HTTPError as e: return e.code,e.read().decode()
p1=req('/projects',{'name':'m2-p1'})[1]['id']; p2=req('/projects',{'name':'m2-p2'})[1]['id']
assert req('/novels',{'name':'missing'})[0] in (400,404)
s,n=req('/novels',{'project_id':p1,'name':'test'}); assert s==201,(s,n)
id=n['id']; a=f'/novels/{id}'; q='?project_id='+p1
assert req(a+'?project_id='+p2)[0]==404
assert len(req('/novels?project_id='+p2)[1])==0
s,c=req(a+'/chapters'+q,{'title':'first','content':'old'}); assert s==200,(s,c)
cid=c['chapterId']; assert c['version']==1
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
 vals=list(pool.map(lambda i:req(a+'/chapters'+q,{'chapterId':cid,'title':'renamed','content':f'v{i}'}),range(8)))
assert all(s==200 for s,_ in vals),vals
assert sorted(v['version'] for _,v in vals)==list(range(2,10)),vals
s,h=req(a+'/chapters/'+cid+'/versions'+q); assert s==200 and len(h)==9 and h[0]['content']=='old',h
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
 vals=list(pool.map(lambda i:req(a+'/bible/versions'+q,{'content':{'i':i}}),range(8)))
assert all(s==200 for s,_ in vals),vals
assert sorted(v['version'] for _,v in vals)==list(range(1,9)),vals
s,b=req(a+'/bible/versions'+q); assert s==200 and len(b)==8 and isinstance(b[0]['content'],dict),b
assert req(a+'/bible/versions?project_id='+p2)[0]==404
print('PASS project isolation, chapter history, 8 concurrent chapter writes, 8 concurrent bible writes and structured readback')


