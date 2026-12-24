"""Memorizza i modelli vocali una volta per deploy e verifica gli SHA-256."""
import hashlib, os, time, tempfile, urllib.request
from pathlib import Path
CARTELLA=Path(__file__).resolve().parent/'voci'
FONTI={
 'giorgio':('kirys79/piper_italiano/resolve/main/Giorgio/giorgio-epoch=5028-step=1098436.onnx','6bfc837a53dd420a7d10e6d237eee2d7d276ee5cb3bf521bfa2b2446d0ff1dc9')
}
def copia(src,dest=None):
    h=hashlib.sha256()
    while True:
        chunk=src.read(1024*1024)
        if not chunk:break
        h.update(chunk)
        if dest:dest.write(chunk)
    return h.hexdigest()
def scarica(nome):
    url,firma=FONTI[nome]
    file=CARTELLA/(nome+'.onnx')
    if file.exists():
        with file.open('rb') as f:
            if copia(f)==firma:return file
    print('Scarico la voce',nome,flush=True)
    for i in range(3):
        try:
            with tempfile.TemporaryDirectory(dir=CARTELLA) as d:
                tmp=Path(d)/'audio.onnx'
                req=urllib.request.Request('https://huggingface.co/'+url,headers={'User-Agent':'QuizStudio/1.0'})
                with urllib.request.urlopen(req,timeout=60) as f,tmp.open('wb') as out:
                    if copia(f,out)!=firma:raise ValueError('Modello incompleto o modificato')
                os.replace(tmp,file)
                print('Modello verificato',nome,flush=True)
                return file
        except (OSError,ValueError) as e:
            print(nome,e,flush=True)
            if i==2:raise
            time.sleep(2**i)

if __name__=='__main__':
    scarica('giorgio')
    import voce
    audio,curva=voce.genera(voce.SALUTO,'giorgio')
    if len(audio)<1000 or not any(curva):raise RuntimeError('Test Giorgio fallito')
    print("Giorgio MP3 OK",len(audio),flush=True)
