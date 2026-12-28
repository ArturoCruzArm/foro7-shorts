"""Pruebas sin red: Meta simulada y archivos en una carpeta temporal.  python pruebas.py"""
import sys,os,json,tempfile,shutil,subprocess,datetime as dt
AQUI=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0,AQUI)
sys.stdout.reconfigure(encoding="utf-8")
sys.dont_write_bytecode=True
import publicar as p
T=tempfile.mkdtemp(); p.HECHOS=T+'/h.json'; p.COLA=T+'/c.json'; p.ERRORES=T+'/e.json'; p.ESPERA=0
os.environ.update(META_TOKEN='SECRETO',FB_PAGE_ID='PG',IG_USER_ID='IG')
p.urllib.request.urlretrieve=lambda u,a: open(a,'wb').write(b'video')
def item(n,h,**k): return dict(file=n+'.mp4',url='https://x/'+n,date=(dt.datetime.now(p.MX)+dt.timedelta(hours=h)).strftime('%Y-%m-%dT%H:%M:%S'),title=n,text='texto '+n,**k)
calls=[]; falla=set(); previos=[]
def pedir(url,token,datos=None,cabeceras=None,cuerpo=None,timeout=0):
    assert 'SECRETO' not in url and 'PTOK' not in url
    calls.append((url.replace(p.API,''),datos))
    if any(f in url for f in falla): raise p.ErrorMeta('simulado')
    if 'fields=username' in url: return {'username':'foro7'}
    if 'access_token' in url: return {'name':'Foro 7','access_token':'PTOK'}
    if cuerpo: return {'success':True}
    if datos is None and ('/media?' in url or '/video_reels?' in url or '/videos?' in url): return {'data':previos}
    if datos and datos.get('upload_phase')=='start': return {'video_id':'V1','upload_url':'https://rupload/V1'}
    if url.endswith('/media'): return {'id':'C1','uri':'https://rupload/C1'}
    if 'status_code' in url: return {'status_code':'FINISHED'}
    if 'fields=status' in url: return {'status':{'video_status':'ready','publishing_phase':{'publish_status':'published'}}}
    return {'id':'ID1','success':True}
p.pedir=pedir
def run(*a): calls.clear(); sys.argv=['x',*a]; return p.main()
H=lambda: p.leer(p.HECHOS,{})
p.guardar(p.COLA,[item('b',-1),item('a',-30,ia=True),item('largo',-0.5,segundos=120),item('futuro',5)])
assert run()==0 and not calls and not H(); print('OK simulacion no llama a Meta')
falla.add('IG/media'); assert run('--publicar')==1; assert set(H()['a.mp4'])=={'facebook'}; print('OK fallo de IG no frena FB')
falla.clear(); assert run('--publicar')==0; h=H(); assert 'instagram' in h['a.mp4'] and 'facebook' in h['b.mp4']; print('OK reintenta IG y FB avanza')
assert run('--publicar')==0; assert any(c[0]=='PG/videos' and c[1] for c in calls) and 'facebook' in H()['largo.mp4']; print('OK >90s va como video')
run('--publicar'); run('--publicar'); n=len(calls); assert 'futuro.mp4' not in H(); assert len(calls)==1; print('OK no adelanta ni repite')
os.remove(p.HECHOS); p.guardar(p.COLA,[item('a',-1,ia=True)])
run('--publicar'); assert sum(1 for c in calls if c[1] and c[1].get('is_ai_generated')=='true')==2; print('OK etiqueta IA')
os.remove(p.HECHOS); t=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S+0000')
previos.append({'id':'YA','description':'texto a','caption':'texto a','timestamp':t,'updated_time':t})
run('--publicar'); assert not any(c[1] for c in calls) and H()['a.mp4']['facebook']['id']=='YA'; print('OK no duplica si ya salio')

# un short que falla 3 veces deja pasar al siguiente
os.remove(p.HECHOS); previos.clear(); p.guardar(p.ERRORES,{})
p.guardar(p.COLA,[item('malo',-3,redes=['instagram']),item('bueno',-1,textos={'instagram':'solo IG'})]); falla.add('IG/media')
for _ in range(3): assert run('--publicar')==1
falla.clear(); assert run('--publicar')==0
assert any((c[1] or {}).get('caption')=='solo IG' for c in calls); h=H()
assert 'malo.mp4' not in h and set(h['bueno.mp4'])=={'facebook','instagram'}; print('OK salta tras 3 fallos, redes y texto por red')
assert 'SECRETO' not in open(p.ERRORES,encoding='utf-8').read()

# historias: cortas sí, largas no
os.remove(p.HECHOS); p.guardar(p.ERRORES,{}); p.guardar(p.COLA,[item('corto',-2,segundos=30),item('medio',-1,segundos=75)])
assert run('--publicar')==0; fb=[c for c in calls if c[0]=='PG/video_stories']; assert [c[1]['upload_phase'] for c in fb]==['start','finish']
assert any((c[1] or {}).get('media_type')=='STORIES' for c in calls)
run('--publicar'); run('--publicar'); h=H(); assert set(h['corto.mp4'])=={'facebook','instagram','historia_facebook','historia_instagram'} and set(h['medio.mp4'])=={'facebook','instagram'}
print('OK historias: salen con los de hasta 60 s y no se repiten')

# TikTok por Zernio
os.remove(p.HECHOS); p.guardar(p.ERRORES,{}); os.environ['ZERNIO_API_KEY']='SKZ'
class Resp:
    def close(self): pass
puts=[]; p.urllib.request.urlopen=lambda r,timeout=0:(puts.append(r),Resp())[1]
estado=['published']; dup=[False]; zc=[]; meta=pedir
def pedir2(url,token,datos=None,cabeceras=None,cuerpo=None,timeout=0):
    if not url.startswith(p.ZERNIO): assert token!='SKZ'; return meta(url,token,datos,cabeceras,cuerpo)
    assert cabeceras['Authorization']=='Bearer SKZ' and 'SKZ' not in url
    r=url[len(p.ZERNIO):]; b=json.loads(cuerpo) if cuerpo else None; zc.append((r,b))
    if b is not None: assert cabeceras['Idempotency-Key']
    if r.startswith('accounts'): return {'data':[{'id':'TT','status':'connected','username':'u'}]}
    if r=='media/uploads': return {'id':'S','uploadUrl':'https://sub/S'}
    if r.endswith('/complete'): return {'url':'https://m/v.mp4'}
    if r=='posts':
        if dup[0]: raise p.ErrorMeta('HTTP 409: duplicate_content')
        return {'id':'P1'}
    return {'status':estado[0],'platforms':[{'platform':'tiktok','status':estado[0],'platformPostUrl':'https://tt/1','error':'x'}]}
p.pedir=pedir2
p.guardar(p.COLA,[item('t',-1,redes=['tiktok'],ia=True)])
estado[0]='failed'; assert run('--publicar')==1 and not H()
estado[0]='processing'; assert run('--publicar')==0 and H()['t.mp4']['tiktok']['id']=='P1'
os.remove(p.HECHOS); estado[0]='published'; assert run('--publicar')==0 and H()['t.mp4']['tiktok']['id']=='https://tt/1'
b=[b for r,b in zc if r=='posts'][-1]; assert b['publishNow'] and b['platforms'][0]['platformOptions']['videoMadeWithAi'] and b['platforms'][0]['accountId']=='TT'
assert all('Authorization' not in r.headers for r in puts) and run('--probar')==0
os.remove(p.HECHOS); dup[0]=True; assert run('--publicar')==0 and H()['t.mp4']['tiktok']['id']=='ya-enviado'
os.remove(p.HECHOS); os.environ['ZERNIO_API_KEY']=''; assert run('--publicar')==0 and not H() and run('--probar')==0
print('OK TikTok: publica, reporta fallo, no duplica y espera si no hay clave')

# Threads por Zernio: apagado de inicio, solo videos desde la fecha, texto corto
os.environ['ZERNIO_API_KEY']='SKZ'; dup[0]=False; p.guardar(p.ERRORES,{}); antes=p.THREADS_DESDE
hoy=dt.datetime.now(p.MX).date().isoformat()
def pedir3(url,token,datos=None,cabeceras=None,cuerpo=None,timeout=0):
    r=pedir2(url,token,datos,cabeceras,cuerpo,timeout)
    if '/posts/' in url: r['platforms'][0]['platform']='threads'
    return r
p.pedir=pedir3; estado[0]='published'
viejo=item('v',0,redes=['threads']); viejo['date']='2026-01-01T12:00:00'
nuevo=item('n',0,redes=['threads']); nuevo['date']=hoy+'T00:00:00'; nuevo['text']='Vals '+'muy bonito 😄 '*80+'\n\n⭐ Tus Estrellas\n#Foro7'
p.guardar(p.COLA,[viejo,nuevo])
p.THREADS_DESDE=''; assert run('--publicar')==0 and not H()
p.THREADS_DESDE=hoy; assert run('--publicar')==0 and list(H())==['n.mp4'] and H()['n.mp4']['threads']['id']=='https://tt/1'
b=[b for r,b in zc if r=='posts'][-1]; assert b['platforms']==[{'platform':'threads','accountId':'TT'}]
assert p.largo_threads(b['content'])<=500 and 'Estrellas' not in b['content'] and '#' not in b['content'] and 'invitados.org' in b['content']
os.remove(p.HECHOS); p.THREADS_DESDE=antes; p.pedir=pedir2; os.environ['ZERNIO_API_KEY']=''
print('OK Threads: apagado de inicio, no publica videos viejos y acorta el texto')

# consultas: estadísticas, comentarios, respuesta y cifrado
import consultas as q, redes as rd
from contextlib import redirect_stdout
import io
posts=[]
def g(ruta,token,datos=None,**k):
    if datos: posts.append((ruta,datos)); return {'id':'R1'}
    f=k.get('fields','')
    if f=='access_token': return {'access_token':'PT'}
    if f=='username': return {'username':'foro7'}
    if ruta=='IG/media' and 'comments.' in f: return {'data':[{'caption':'A\nb','permalink':'u','comments':{'data':[
        {'id':'1','text':'precio?','username':'ana','timestamp':'2026-12-27T01:00:00+0000'},
        {'id':'2','text':'wow','username':'luz','timestamp':'2026-12-26T01:00:00+0000','replies':{'data':[{'username':'foro7'}]}},
        {'id':'3','text':'yo','username':'foro7','timestamp':'x'}]}},{'caption':'sin'}]}
    if ruta=='IG/media': return {'data':[{'id':'m1','caption':'uno','timestamp':'2026-12-01T','permalink':'u'},{'id':'m2','caption':'dos','timestamp':'2026-12-02T'}]}
    if ruta=='m1/insights': raise p.ErrorMeta('sin datos')
    if ruta=='m2/insights': return {'data':[{'name':'views','values':[{'value':50}]}]}
    if ruta=='PG/video_reels' and 'views' in f: raise p.ErrorMeta('fb caido')
    if ruta=='me/adaccounts': return {'data':[{'id':'act_1'}]}
    if ruta=='act_1/ads': return {'data':[{'creative':{'effective_object_story_id':'PG_5'}},{'creative':{}},{'creative':{'effective_object_story_id':'PG_6'}}]}
    if ruta=='PG_6': raise p.ErrorMeta('no existe')
    if ruta=='PG_5': return {'message':'Anuncio','comments':{'data':[{'id':'5_1','message':'costo','created_time':'2026-12-15'}]}}
    if ruta in('PG/video_reels','PG/published_posts'): return {'data':[{'description':'V','comments':{'data':[{'id':'9_7','message':'hola','from':{'id':'x','name':'Leo'},'created_time':'2026-12-27'},{'id':'9_8','message':'gracias','from':{'id':'PG'}}]}}]}
    raise AssertionError(ruta)
p.graph=g; os.chdir(T)
def consulta(que,**d):
    os.environ.update(QUE=que,**{k.upper():v for k,v in d.items()}); b=io.StringIO()
    with redirect_stdout(b): q.main()
    assert b.getvalue().strip()=='Consulta terminada.'  # nada de contenido en registros públicos
    subprocess.run([shutil.which('openssl'),'cms','-encrypt','-binary','-aes-256-cbc','-in','salida.json','-outform','DER','-out','s.cms',os.path.join(AQUI,'llave_publica.pem')],check=True)
    crudo=open('s.cms','rb').read(); assert b'precio?' not in crudo
    return json.loads(rd.descifrar('s.cms'))
rd.pedir_consulta=consulta
c=rd.comentarios(); assert [x['id'] for x in c['instagram']]==['1'] and [x['id'] for x in c['facebook']]==['9_7','5_1']
assert len(rd.comentarios(todos=True)['instagram'])==2
e=rd.estadisticas(); assert e['instagram']['mejores'][0]['vistas']==50 and 'aviso' in e['instagram']['mejores'][1] and e['error_facebook']=='fb caido'
assert rd.responder_comentario('instagram','1','Hola')['id']=='R1' and posts==[('1/replies',{'message':'Hola'})]
def g2(ruta,token,datos=None,**k):
    assert datos is None
    if ruta=='me/adaccounts': return {'data':[{'id':'act_1','name':'F'}]}
    if ruta=='act_1/campaigns': return {'data':[{'id':k.get('after','c1')}],'paging':{} if k.get('after') else {'next':'x','cursors':{'after':'c2'}}}
    if ruta=='act_1/ads': raise p.ErrorMeta('no')
    if ruta=='PG': return {'access_token':'PT'}
    return {'data':[]}
p.graph=g2; a=consulta('campanas')['anuncios'][0]; assert [x['id'] for x in a['campanas']]==['c1','c2'] and 'aviso' in a['anuncios']; p.graph=g
assert 'error' in consulta('responder',red='instagram',comentario='1/../x',texto='a') and len(posts)==1
os.chdir(AQUI); print('OK consultas: privadas, cifradas, y responde solo lo pedido')

# campañas: siempre apagadas, con tope, y sin duplicar al repetir
hechas={}; cambios=[]; version=['x']
def g3(ruta,token,datos=None,**k):
    if ruta=='PG': return {'access_token':'PT'}
    if datos is None: return {'data':[{'id':i,'name':d['name'],'creative':{'name':json.loads(d.get('creative','{}')).get('name',version[0])}} for i,(r,d) in hechas.items() if r==ruta.split('/')[-1]]}
    if ruta in hechas: cambios.append(ruta); return {'success':True}
    if ruta.endswith('adimages'): return {'images':{'b':{'hash':'H'}}}
    i=str(len(hechas)); hechas[i]=(ruta.split('/')[-1],datos); return {'id':i}
p.graph=g3; os.chdir(T); r1=consulta('crear_campanas')['campanas']; n=len(hechas); r2=consulta('crear_campanas')['campanas']; os.chdir(AQUI)
assert r1==r2 and n==len(hechas)==13 and len(r1)==4 and not cambios
C=[d for r,d in hechas.values() if r=='campaigns']; S=[d for r,d in hechas.values() if r=='adsets']
assert all(d['status']=='PAUSED' for d in C) and [d['lifetime_budget'] for d in S]==['30000']*4 and all('daily_budget' not in d for d in S)
assert all(S[i]['end_time']<S[i+1]['start_time'] for i in range(3)); print('OK campañas: apagadas, tope de $300 y sin duplicar')

# herramienta: línea de texto y MCP, sobre una copia
C=T+'/copia'; os.mkdir(C)
for f in ('publicar.py','redes.py'): shutil.copy(os.path.join(AQUI,f),C)
cola=[item('p1',-2),item('p2',30)]; p.guardar(C+'/cola.json',cola)
def cli(*a):
    r=subprocess.run([sys.executable,C+'/redes.py',*a],capture_output=True,text=True,encoding='utf-8',cwd=T); return r.returncode,r.stdout
c,o=cli('estado'); e=json.loads(o); assert c==0 and e['pendientes']==2 and e['atrasados']==1 and not e['conectado_a_github']
assert cli('sincronizar')[0]==1 and cli('ejecutar','--modo','publicar')[0]==1; print('OK estado; sin GitHub no sube ni publica')
c,o=cli('agregar','--url','https://x/n.mp4','--titulo','Ñandú 💍','--texto','hola'); n=json.loads(o); assert c==0 and n['date']>cola[1]['date']
assert dt.datetime.fromisoformat(n['date']).hour==(12 if dt.datetime.fromisoformat(n['date']).weekday()>=5 else 20)
for mal in (['--url','https://x/n.mp4','--titulo','a','--texto','b'],['--url','https://x/z.mp4','--titulo','a','--texto','b'*2201],
  ['--url','https://x/z.mp4','--titulo','a','--texto','b','--redes','mastodon'],['--url','https://x/z.mp4','--titulo','a','--texto','b','--fecha','mañana'],
  ['--url','https://x/z.mp4']): assert cli('agregar',*mal)[0]==1,mal
print('OK agrega en el día libre y rechaza lo inválido')
msgs=[{'id':1,'method':'initialize','params':{'protocolVersion':'2025-06-18'}},{'method':'notifications/initialized'},{'id':2,'method':'tools/list'},
 {'id':3,'method':'tools/call','params':{'name':'editar','arguments':{'archivo':'n.mp4','texto':'nuevo ñ'}}},
 {'id':4,'method':'tools/call','params':{'name':'quitar','arguments':{'archivo':'n.mp4'}}},
 {'id':5,'method':'tools/call','params':{'name':'editar','arguments':{'archivo':'nada.mp4','texto':'x'}}},{'id':6,'method':'otro'}]
r=subprocess.run([sys.executable,C+'/redes.py','mcp'],input='\n'.join(json.dumps({'jsonrpc':'2.0',**m}) for m in msgs),capture_output=True,text=True,encoding='utf-8')
R={x['id']:x for x in map(json.loads,r.stdout.splitlines())}; assert len(R)==6,r.stderr
assert len(R[2]['result']['tools'])==12 and 'nuevo ñ' in R[3]['result']['content'][0]['text'] and not R[4]['result']['isError'] and R[5]['result']['isError'] and 'error' in R[6]
assert len(p.leer(C+'/cola.json',[]))==2 and p.leer(C+'/retirados.json',[])[0]['file']=='n.mp4'; print('OK MCP: lista, edita, retira y avisa errores')
shutil.rmtree(T); print('TODO BIEN')
