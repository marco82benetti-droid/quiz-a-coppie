import os,json,threading,hashlib,base64,secrets,time
lock=threading.RLock()
root=os.getenv('QUIZ_DATA','dati')
def leggi(k):
    try:
        with open(os.path.join(root,k+'.json'),encoding='utf8') as f:return json.load(f)
    except FileNotFoundError:return []
def salva(k,x):
    os.makedirs(root,exist_ok=True)
    p=os.path.join(root,k+'.json')
    with open(p+'.tmp','w',encoding='utf8') as f:json.dump(x,f,ensure_ascii=False)
    os.replace(p+'.tmp',p)
def registra(t,c,ids):
    with lock:
        v=[x['nome'] for x in c if x['punti']==c[0]['punti'] and (not ids or x['id'] in ids)]
        salva('storico',[[time.strftime('%d/%m/%Y %H:%M UTC',time.gmtime()),t,v,[[x['nome'],x['punti']] for x in c]]]+leggi('storico')[:99])
def applica(d,m,temi,rows=None):
    with lock:
        dati={k:list(v) for k,v in d.items()}
        for row in leggi('quiz') if rows is None else rows:
            t=row['tipo']
            i=row['id']
            if t not in dati or type(i)!=int or not 0<=i<=len(dati[t]):raise ValueError()
            q=dict(dati[t][i]) if i<len(dati[t]) else {}
            cat=row['categoria'].strip()
            k=next((k for k in temi if temi[k]==cat),'p'+hashlib.sha256(cat.encode()).hexdigest()[:10])
            if not 1<=len(cat)<=35 or row['livello'] not in (1,2,3):raise ValueError()
            temi[k]=cat
            text=row['domanda'].strip()
            ans=row['risposte']
            if not 1<=len(text)<=230 or not all(isinstance(a,str) and 0<len(a.strip())<=100 for a in ans):raise ValueError()
            a=ans[0]
            if t=='verofalso':
                if a.lower() not in ('vero','falso'):raise ValueError()
                a=a.lower()=='vero'
            elif t in ('stima','prezzo'):
                a=float(a.replace(',','.'))
                if not 0<=a<=1e12:raise ValueError()
            elif len(ans)!=4 or len(set(ans))!=4:raise ValueError()
            q.update(domanda=text,livello=int(row['livello']),categoria=k,giusta=a,sbagliate=ans[1:])
            if row.get('file'):
                head,data=row['file'].split(',',1)
                raw=base64.b64decode(data,validate=True)
                if len(raw)>2000000:raise ValueError()
                if raw.startswith(b'\xff\xd8'):ext='jpg'
                elif raw.startswith(b'\x89PNG'):ext='png'
                elif raw.startswith(b'ID3') or raw[:2] in (b'\xff\xfb',b'\xff\xf3',b'\xff\xf2'):ext='mp3'
                else:raise ValueError()
                if (ext=='mp3')!=(t in ('suono','canzone')):raise ValueError()
                f=('suoni/' if ext=='mp3' else 'foto/')+hashlib.sha256(raw).hexdigest()+'.'+ext
                m.zip[f]=raw
                q['file']=f
            if t in ('immagine','suono','canzone') and not q.get('file'):raise ValueError()
            if t=='memoria' and 'sequenza' not in q:raise ValueError()
            dati[t][i:i+1]=[q]
        return dati
def admin(web,n):
    pwd=os.getenv('QUIZ_ADMIN_PASSWORD','')
    if not pwd or not secrets.compare_digest(web.headers.get('X-Admin',''),base64.b64encode(pwd.encode()).decode()):
        web.close_connection=True
        return web.manda({'errore':'Imposta QUIZ_ADMIN_PASSWORD oppure verifica la password.'},stato=403)
    try:
        with lock:
            import __main__
            req=json.loads(web.rfile.read(n))
            rows=leggi('quiz')
            if 'row' in req:
                r=req['row']
                old=next((x for x in rows if (x['tipo'],x['id'])==(r['tipo'],r['id'])),None)
                if old:
                    if not r.get('file'):r['file']=old.get('file')
                    rows[rows.index(old)]=r
                else:rows.append(r)
            if 'importa' in req:rows=req['importa']
            temi=dict(web.temi)
            dati=applica(web.stanze.domande,web.media,temi,rows)
            if 'row' in req or 'importa' in req:
                if len(json.dumps(rows).encode())>28000000:raise ValueError()
                salva('quiz',rows)
            if req.get('backup'):return web.manda(dict(rows=rows))
            return web.manda(dict(dati=dati,temi=temi,storico=leggi('storico')))
    except Exception:return web.manda({'errore':'Verifica dati, risposte, formato del file e spazio disponibile.'},stato=400)
