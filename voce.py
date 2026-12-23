"""Voce italiana locale per i browser che riproducono MP3."""
import os, threading, functools, json, re
from pathlib import Path
BASE=Path(__file__).parent
lock=threading.Lock()
motore=None
errore=None
def prepara():
    global motore,errore
    try:
        from piper_tts import PiperVoice,PiperConfig
        import onnxruntime as ort, lameenc
        f=BASE/'it_IT-riccardo-x_low.onnx'
        model=str(f)
        if (BASE/'voce_it_1.bin').exists():
            import hashlib
            model=(BASE/'voce_it_1.bin').read_bytes()+(BASE/'voce_it_2.bin').read_bytes()
            if hashlib.sha256(model).hexdigest()!='1368de15f123275a7ef951c9e5e30be0f58a032daa14a0da44037443c1d1d21b':
                raise ValueError('Modello vocale incompleto')
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=2
        opts.inter_op_num_threads=1
        motore=PiperVoice(session=ort.InferenceSession(model,sess_options=opts,providers=['CPUExecutionProvider']),
                         config=PiperConfig.from_dict(json.loads(Path(str(f)+'.json').read_text('utf8'))))
        print('Voce italiana pronta',flush=True)
    except Exception as exc:
        errore=str(exc)
        print('Voce locale non disponibile:',exc,flush=True)

@functools.lru_cache(maxsize=100)
def genera(t):
    import lameenc
    from piper_tts import SynthesisConfig
    enc=lameenc.Encoder()
    enc.set_bit_rate(64)
    enc.set_in_sample_rate(16000)
    enc.set_channels(1)
    enc.set_quality(3)
    t=re.sub(r'[^\w\s.,!?%°+€:\-’\x27]',' ',t[:480])
    import numpy as np
    out=bytearray()
    segnale=[]
    for chunk in motore.synthesize(t,syn_config=SynthesisConfig(length_scale=.97,noise_scale=.55,noise_w_scale=.63)):
        raw=chunk.audio_int16_bytes
        segnale.append(raw+bytes(3200))
        out.extend(enc.encode(raw))
        out.extend(enc.encode(bytes(3200)))
    # Finestre di 50 ms, con compensazione per il ritardo MP3.
    a=np.frombuffer(b"".join(segnale),dtype="<i2").astype(np.float32)
    a=np.pad(a,(0,(-len(a))%800)).reshape(-1,800)
    energia=np.sqrt((a*a).mean(axis=1))
    picco=max(300,float(np.percentile(energia,92)))
    curva=np.sqrt(np.clip((energia-picco*.038)/picco,0,1))
    return bytes(out)+enc.flush(),[0]+np.rint(curva*100).astype(int).tolist()+[0,0]

def mp3(t):
    if not lock.acquire(timeout=3):return None
    try:
        if motore is None and not errore:prepara()
        if motore:return genera(t)
    except Exception as exc:print('Sintesi:',exc,flush=True)
    finally:lock.release()

def frase(s,idx):
    f=s['fase']
    if f=='lobby':
        return 'Benvenuti, '+s['coppie'][-1]['nome']+'!' if s['coppie'] else 'Benvenuti in studio! Inquadrate il codice e preparatevi a giocare.'
    if f=='tutorial':return s['slide']['titolo']+'. '+' '.join(s['slide']['righe'])
    if f=='presenta':
        for c in s['coppie']:
            if c['id']==s['presenta']:
                return 'Un applauso per '+c['nome']+'!'+('' if s['singoli'] else ' Ecco a voi, '+' e '.join(m['nome'] for m in c['membri'])+'!')
        return 'Signore e signori, benvenuti a Quiz a coppie! Conosciamo i concorrenti di stasera.'
    if f=='intro':
        nome={'prenota':'Mano sul pulsante!','chi':'Chi sono?','suono':'Che suono è?','film':'Indovina il film!','immagine':'Immagine misteriosa!','stima':'Fate una stima!','verofalso':'Vero o falso?'}[s['tipo']]
        regola={'prenota':'Chi preme per primo risponde. Attenzione, un errore costa cinquanta punti.','chi':'Ascoltate gli indizi e prenotatevi appena riconoscete il personaggio.','suono':'Ascoltate e premete il pulsante appena riconoscete il suono.','film':'Scoprite il titolo nascosto nelle figure e premete il pulsante.','immagine':'Appena riconoscete la foto, premete il pulsante.','stima':'Scrivete un numero sul telefono. Vince chi si avvicina di più.','verofalso':'Rispondete sul telefono. Più siete veloci, più punti guadagnate.'}
        return ('Ultima domanda, punti doppi! ' if s['doppia'] else '')+nome+(' '+regola[s['tipo']] if s['prima'] else '')
    if f=='prenotato':return 'Risponde '+s.get('chi',{}).get('nome','chi si è prenotato')+'!'
    if f=='domanda':
        clues=s.get('media',{}).get('indizi',[])
        if clues and 1<=idx<=len(clues):return clues[idx-1]
        if any(c['bloccata'] for c in s['coppie']):return 'Peccato! Chi ci prova?'
        return s['domanda']+(' Vero o falso?' if s['tipo']=='verofalso' else '')
    if f=='esito':
        if s['vincitore']:return 'Esatto! '+s['risposta']+'. Grande, '+s['vincitore']+'!'
        return 'La risposta è, '+s['risposta']+'. '+s['nota']
    if f=='suspense':return 'E adesso, il momento della verità!'
    if f=='finale' and s['coppie']:
        p=max(c['punti'] for c in s['coppie'])
        return 'Complimenti a '+' e '.join(c['nome'] for c in s['coppie'] if c['punti']==p)+', con '+str(p)+' punti!'
    return ''
