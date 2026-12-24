"""Voce italiana locale per i browser che riproducono MP3."""
import os, threading, functools, json, re
from pathlib import Path
BASE=Path(__file__).parent
lock=threading.Lock()
import tempfile,hashlib,gc
FIRME={'giorgio': '6bfc837a53dd420a7d10e6d237eee2d7d276ee5cb3bf521bfa2b2446d0ff1dc9', 'ugo': '8be36a89f0f11f8a87751e7cf25ae5c07d1ff1c46c3ccb0fd3541102a1e9476d'}
motore=None
corrente=None
SALUTO="Ecco a voi, Quiz a coppie! Ci siete tutti? E allora, si gioca!"

def prepara(nome):
    global motore,corrente
    if motore is not None and corrente==nome:return
    from piper_tts import PiperVoice,PiperConfig
    import onnxruntime as ort
    if nome not in FIRME:raise ValueError("Voce sconosciuta")
    motore=None
    corrente=None
    gc.collect()
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=1
    opts.inter_op_num_threads=1
    opts.enable_cpu_mem_arena=False
    opts.enable_mem_pattern=False
    opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    config=json.loads((BASE/'voci'/(nome+'.json')).read_text('utf8'))
    from scarica_voci import scarica
    path=scarica('giorgio')
    motore=PiperVoice(session=ort.InferenceSession(str(path),sess_options=opts,providers=['CPUExecutionProvider']),
                      config=PiperConfig.from_dict(config))
    corrente=nome
    print('Voce italiana pronta',nome,flush=True)

@functools.lru_cache(maxsize=12)
def genera(t,nome):
    import numpy as np,lameenc
    from piper_tts import SynthesisConfig
    prepara(nome)
    rate=motore.config.sample_rate
    enc=lameenc.Encoder()
    enc.set_bit_rate(96)
    enc.set_in_sample_rate(rate)
    enc.set_channels(1)
    enc.set_quality(3)
    t=re.sub(r"[^\w\s.,!?%°+€:'’—…-]"," ",t).replace("…","...").strip()
    out=bytearray()
    segnale=[]
    # Il modello mantiene la propria intonazione. Le pause seguono il testo.
    for parte in re.split(r"(?<=[?!.])\s+",t):
        if not parte.strip():continue
        pausa=310 if parte.endswith("...") else 140 if parte.endswith("?") else 100
        durata=1.04
        if parte.endswith("!") and len(parte)<28:durata*=.96
        cfg=SynthesisConfig(length_scale=durata,noise_scale=.665,noise_w_scale=.66)
        for chunk in motore.synthesize(parte,syn_config=cfg):
            x=np.frombuffer(chunk.audio_int16_bytes,dtype="<i2")
            nz=np.flatnonzero(np.abs(x.astype(np.int32))>145)
            if not len(nz):continue
            raw=x[max(0,nz[0]-660):nz[-1]+1100].tobytes()+bytes(2*int(pausa*rate/1000))
            segnale.append(raw)
            out.extend(enc.encode(raw))
    if not segnale:raise ValueError("Frase vuota")
    a=np.frombuffer(b"".join(segnale),dtype="<i2").astype(np.float32)
    pos=np.arange(0,len(a),rate/20).astype(int)
    rms=np.sqrt(np.add.reduceat(a*a,pos)/np.diff(np.append(pos,len(a))))
    picco=max(300,float(np.percentile(rms,92)))
    curva=np.sqrt(np.clip((rms-picco*.038)/picco,0,1))
    return bytes(out)+enc.flush(),[0]+np.rint(curva*100).astype(int).tolist()+[0]

def mp3(t,nome="giorgio"):
    if not lock.acquire(timeout=30):return None
    try:return genera(t,"giorgio")
    except Exception as exc:print('Sintesi:',exc,flush=True)
    finally:lock.release()

def frase(s,idx):
    import prove
    f=s['fase']
    if f=='intro' and s['tipo'] in prove.nomi:return prove.nomi[s['tipo']]+'. '+prove.regole[s['tipo']]
    if f=='esito' and s.get('commento'):return 'La risposta è '+s['risposta']+'. '+s['commento']
    if f=='raffica':return 'Sessanta secondi! Vero o falso sul telefono. Venti punti per ogni centro, meno dieci per ogni errore!'
    if f=='puntata':return ['Finalissima! Fate la vostra puntata!','Secondo round! Quanto rischiate?','Siamo a metà. Chi osa di più?','Penultima puntata. Fate i vostri conti!','Tutto si decide qui! Ultima puntata!'][s['num']-1]
    if f=='duello':return s['quesito']
    if f=='verdetto':return 'La risposta esatta è... '+s['soluzione']
    if f=='finale' and s.get('finalisti'):s=dict(s,coppie=[c for c in s['coppie'] if c['id'] in s['finalisti']])
    n=s.get('num',1)-1
    def scegli(*testi):return testi[n%len(testi)]
    if f=='categoria':
        nome=s['sceglie']
        return scegli(f"Tocca a {nome}! Su che cosa ci giochiamo i punti?",
                      f"{nome}, a voi la scelta! Qual è il vostro cavallo di battaglia?",
                      f"Vediamo cosa sceglie {nome}! Io un consiglio ce l'avrei... ma non posso dirlo!",
                      f"{nome}, scegliete la categoria. Stupitemi!") if not s['singoli'] else scegli(
                      f"{nome}, scegli tu! Qual è il tuo pezzo forte?",
                      f"{nome}, è il tuo turno. Su cosa puntiamo?",
                      f"Forza, {nome}! Scegli la categoria e sorprendici!")
    if f=='lobby':
        if not s['coppie']:return "Benvenuti! Prendete il telefono, inquadrate il codice e accomodatevi. Il divano va benissimo!"
        nome=s['coppie'][-1]['nome']
        return [f"Un applauso per {nome}!",f"Ecco {nome}! Si comincia bene!",f"Ma guarda chi c'è! {nome}!",f"Si unisce alla festa anche {nome}!"][len(s['coppie'])%4]
    if f=='tutorial':return s['slide']['titolo']+'. '+' '.join(s['slide']['righe'])
    if f=='presenta':
        for i,c in enumerate(s['coppie']):
            if c['id']==s['presenta']:
                nome=c['nome']
                ingresso=["Fatevi sentire per ","Un bell'applauso per ","In prima fila voglio vedere ","E adesso occhi puntati su "][i%4]
                return ingresso+nome+'!'+('' if s['singoli'] else ' Forza, '+' e '.join(m['nome'] for m in c['membri'])+'!')
        return "Ci siamo! "+s["titoloEvento"]+"! Che vinca il migliore!"
    if f=='intro':
        nome={'prenota':'Mano sul pulsante!','chi':'Chi sono?','suono':'Che suono è?','film':'Indovina il film!','immagine':'Immagine misteriosa!','stima':'Fate una stima!','verofalso':'Vero o falso?'}[s['tipo']]
        regola={'prenota':'Chi preme per primo risponde. Attenzione, un errore costa cinquanta punti.','chi':'Ascoltate gli indizi e prenotatevi appena riconoscete il personaggio.','suono':'Ascoltate e premete il pulsante appena riconoscete il suono.','film':'Scoprite il titolo nascosto nelle figure e premete il pulsante.','immagine':'Appena riconoscete la foto, premete il pulsante.','stima':'Scrivete un numero sul telefono. Vince chi si avvicina di più.','verofalso':'Rispondete sul telefono. Più siete veloci, più punti guadagnate.'}
        if s['doppia']:return "Ultima domanda! Vale doppio!"
        if s['prima']:return nome+' '+regola[s['tipo']]
        return scegli(nome,"Pronti? Via!","Occhio a questa!","Ci siamo? Si va!","E ora si ragiona!")
    if f=='prenotato':
        nome=s.get('chi',{}).get('nome','')
        return scegli(f"Vai, {nome}!",f"{nome}, a te!",f"Forza, {nome}!")
    if f=='domanda':
        clues=s.get('media',{}).get('indizi',[])
        if clues and 1<=idx<=len(clues):return clues[idx-1]
        if any(c['bloccata'] for c in s['coppie']):return scegli('Per un pelo! Chi ci prova?', 'Niente da fare! Chi la sa?', 'Riproviamo! Chi si butta?')
        return s['domanda']+(' Vero o falso?' if s['tipo']=='verofalso' else '')
    if f=='esito':
        risposta=s['risposta']
        chi=s['vincitore']
        if chi:
            return scegli(f"Grande, {chi}! Era proprio {risposta}.",
                          f"{risposta}! {chi}, ma come hai fatto?",
                          f"Risposta esatta! {risposta}. Un applauso per {chi}!",
                          f"{chi}, che colpo! La risposta giusta è {risposta}.",
                          f"Proprio così, {chi}! {risposta}. Questa la sapevi!")
        if s['tipo'] in ('stima','prezzo'):
            primi=[c['nome'] for r in s['righe'] if r['primo'] for c in s['coppie'] if c['id']==r['cid']]
            return "Il numero giusto era "+risposta+". "+("Un applauso per "+' e '.join(primi)+"!" if primi else "La prossima, proviamo a indovinare!")
        bene=any(c['delta']>0 for c in s['coppie'])
        reazione=(scegli("Bravi, non ci siete cascati!","E vai!","Bella risposta!") if bene else
                  scegli("Questa era tosta!","Qui ci cascavo anch'io!","Ve lo dico?","Ah, che trabocchetto!"))
        return reazione+" La risposta è "+risposta+". "+s.get('nota','')
    if f=='suspense':return "Un attimo... fatemi controllare i punti. Ci siamo!"
    if f=='finale' and s['coppie']:
        p=max(c['punti'] for c in s['coppie'])
        primi=[c['nome'] for c in s['coppie'] if c['punti']==p]
        if len(s['coppie'])==1:return f"{primi[0]}, hai fatto {p} punti! Ci riproviamo?"
        if len(primi)>1:return "Incredibile, pari merito! Un applauso per "+' e '.join(primi)+f", con {p} punti!"
        return f"Con {p} punti, il primo posto va a... {primi[0]}! Voglio sentire gli applausi anche dal divano!"
    return ''
