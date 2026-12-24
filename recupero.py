"""Checkpoint atomici locali. La directory deve essere privata e persistente."""
import os,pickle,time,threading
from pathlib import Path
ROOT=Path(os.getenv('QUIZ_DATA','dati'))/'partite'
def salva(c,g,media):
    if g.robot:return
    ROOT.mkdir(parents=True,exist_ok=True)
    p=ROOT/(c+'.bin'); tmp=p.with_suffix('.tmp')
    state={k:v for k,v in vars(g).items() if k not in ('lock','cambio')}
    with tmp.open('wb') as f:pickle.dump((time.time(),time.monotonic(),state,media.sale,dict(media.indice)),f)
    os.replace(tmp,p)
def elimina(c):
    (ROOT/(c+'.bin')).unlink(missing_ok=True)
def carica(cls,media):
    out={}
    for p in ROOT.glob('*.bin'):
        try:
            with p.open('rb') as f:wall,mono,state,sale,indice=pickle.load(f)
            if time.time()-wall>3600:continue
            g=cls.__new__(cls);g.__dict__.update(state);g.lock=threading.RLock();g.cambio=threading.Condition(g.lock)
            now=time.monotonic();g.vista=now
            if g.fine is not None:g.fine=now+max(1,g.fine-mono)
            for x in g.giocatori.values():x['visto']=now
            media.indice.update(indice);media.sale=sale
            out[p.stem]=g
        except Exception as e:print('Recupero:',repr(e),flush=True)
    return out
