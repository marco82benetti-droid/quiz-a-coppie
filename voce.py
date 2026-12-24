"""Lettore di registrazioni Ugo. Nessun modello caricato dal server."""
import hashlib,functools,json,os
from pathlib import Path
CARTELLA=Path(__file__).parent/'audio_ugo'
SALUTO="Ecco a voi, Quiz a coppie! Ci siete tutti? E allora, si gioca!"
BASE="Guarda lo schermo e prepara la risposta!"
def percorso(t):
    return CARTELLA/(hashlib.sha256(t.encode()).hexdigest()+'.clip')
import zipfile
archivi=[zipfile.ZipFile(p) for p in sorted(Path(__file__).parent.glob('ugo_*.dat'))]
banchi={n:z for z in archivi for n in z.namelist()}
@functools.lru_cache(maxsize=5)
def mp3(t,nome='ugo'):
    for testo in (t,BASE):
        try:
            key=percorso(testo).name
            b=banchi[key].read(key)
            n=int.from_bytes(b[:4],'big')
            return b[4+n:],list(b[4:4+n])
        except (OSError,KeyError,zipfile.BadZipFile):continue
    return None

def frase(s,idx):
    import prove
    f=s['fase']
    n=s.get('num',1)-1
    if f=='lobby':return "Benvenuti! Prendete il telefono e inquadrate il codice. Il divano va benissimo!" if not s['coppie'] else ['Benvenuti in studio!','Un applauso per il nuovo arrivo!','Ci siamo quasi!'][len(s['coppie'])%3]
    if f=='tutorial':
        d=s['slide']
        if s['si']==0:return 'Ecco come si gioca. '+' '.join(d['righe'])
        if d['titolo']=='Comandi e uscita':return 'Chi guida la partita può mettere in pausa, andare avanti o terminare dal telefono. Per uscire, toccate Esci due volte. Pronti? Buon divertimento!'
        if d['titolo']=='Punti e classifica':return "L’ultima domanda vale doppio! Alla fine vedremo la classifica e scopriremo chi ha il dito più veloce!"
        return d['titolo']+'. '+' '.join(d['righe'])
    if f=='presenta':return 'Un applauso per chi entra in studio!' if s['presenta'] is not None else 'Ci siamo! Che vinca il migliore!'
    if f=='categoria':return ['Tocca a voi! Scegliete la categoria.','Su quale argomento puntiamo?','Occhio al tempo. Scegliete sul telefono!'][n%3]
    if f=='intro':
        import quiz_server as q
        k=s['tipo']
        titolo=q.TESTI_PROVE[k][0]
        if s['doppia']:return "Ultima domanda, punti doppi!"
        if s['prima']:return titolo+'. '+q.TESTI_PROVE[k][2][0]
        return titolo+'!'
    if f=='domanda':
        if any(c['bloccata'] for c in s['coppie']):return 'Per un pelo! Chi ci prova?'
        return domanda(s['tipo'],s['domanda'],s.get('media',{}).get('indizi',[]),idx)
    if f=='prenotato':return ['A te la risposta!','Vai, ti ascolto!','È il tuo momento!'][n%3]
    if f=='esito':
        if s.get('commento','').startswith('Sorpasso'):return 'Sorpasso! Cambia la testa della classifica!'
        if any(c['delta']>0 for c in s['coppie']):return ['Che colpo!','Bravissimi! Occhio alla classifica!','Ottimo! Avanti così!'][n%3]
        return ['Questa era difficile!','Ecco la soluzione!','Ci rifacciamo alla prossima!'][n%3]
    if f=='raffica':return 'Sessanta secondi! Vero o falso sul telefono. Venti punti per ogni centro, meno dieci per ogni errore!'
    if f=='puntata':return ['Finalissima! Fate la vostra puntata!','Secondo turno! Quanto rischiate?','Siamo a metà. Chi osa di più?','Penultima puntata. Fate i vostri conti!','Tutto si decide qui! Ultima puntata!'][n]
    if f=='duello':return s['quesito']
    if f=='verdetto':return 'Ecco la risposta esatta!'
    if f=='suspense':return 'Un attimo... fatemi controllare i punti. Ci siamo!'
    if f=='finale':return 'Un applauso per il vincitore! Che partita!' if len(s['coppie'])>1 else 'Ecco il tuo risultato! Proviamo a battere il record?'
    return ''

def domanda(t,testo,indizi=(),idx=0):
    if t=='chi' and 1<=idx<=len(indizi):return indizi[idx-1]
    generiche=dict(differenze='In quale posizione cambia il simbolo?',rebus='Risolvi il rebus sullo schermo!',parola='Quali lettere mancano?',ordine='Dal più antico al più recente. Qual è la sequenza giusta?',film='Che film è?',immagine='Riconosci la foto?',chi='Chi sono?',suono='Ascoltate!',canzone='Che canzone è?')
    return generiche.get(t,testo+(' Vero o falso?' if t=='verofalso' else ''))
