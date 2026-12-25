# -*- coding: utf-8 -*-
"""QUIZ SHOW - versione online (Render o simili; Python con sintesi vocale locale opzionale).
Schermo (PC o smart TV):  https://<indirizzo>/tv   crea una partita con il suo codice
Telefoni:                 https://<indirizzo>/     chiede il codice (il QR lo contiene gia')
"""
import voce,prove,archivio,recupero
import hashlib, json, os, random, re, secrets, sys, threading, time, zipfile
from urllib.parse import parse_qs, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

QUI = os.path.dirname(os.path.abspath(__file__))
PORTA = int(os.environ.get("PORT", 8090))   # Render assegna la porta da solo
LETTERE = "ABCDEFGHJKLMNPQRSTUVWXYZ"          # senza I e O, facili da confondere
MAX_STANZE = 40
ATTESA = 4                                   # secondi: il server risponde subito se cambia qualcosa, se no dopo 4
SCADENZA_STANZA = 3600                       # secondi senza TV ne' telefoni

# ---- Regole modificabili ----
SEC = {"benvenuto": 6.5, "presenta": 6.5, "regole": 8, "suspense": 5, "intro": 3.0, "prenota": 20, "rispondi": 8, "verofalso": 12, "stima": 30,
       "immagine": 24, "suono": 24, "film": 26, "chi": 32, "esito": 10}
PUNTI_PRENOTA, PENALITA = 100, 50
PUNTI_STIMA = [150, 75, 40]
BONUS_CENTRO = 50
BONUS_INTESA = 50
MAX_COPPIE, MAX_SINGOLI = 8, 10

TEMI = {"sport":"Sport", "geografia":"Geografia", "storia":"Storia", "scienza":"Scienza",
        "cinema":"Cinema e TV", "musica":"Musica", "natura":"Animali e natura", "cucina":"Cucina",
        "videogiochi":"Videogiochi", "cultura":"Cultura generale", "curiosita":"Curiosità e divertimento"}
TIPI = ("prenota", "verofalso", "stima", "immagine", "suono", "film", "chi")
PULSANTE = ("prenota", "immagine", "suono", "film", "chi")   # prove con la prenotazione
TIPI+=tuple(prove.nomi)
PULSANTE+=tuple(prove.nomi)[:-1]
SEC.update({k:30 for k in prove.nomi})
LIVELLI = {"bambini": (1,), "famiglia": (1, 2), "adulti": (2, 3), "tutto": (1, 2, 3)}
COLORI = ["#FF6B5E", "#4FA3FF", "#3DDC84", "#FFC629", "#C58BFF", "#FF8AD1", "#3FE0E0", "#FF9F45", "#B8E986", "#D9C7FF"]


# ---------------------------------------------------------------- domande
def carica_domande():
    percorso = os.path.join(QUI, "domande.json")
    with open(percorso, encoding="utf-8-sig") as f:
        dati = json.load(f)
    for tipo in TIPI:
        for i, q in enumerate(dati.get(tipo, []), 1):
            dove = "domande.json, sezione '%s', domanda n. %d" % (tipo, i)
            if not q.get("domanda") or q.get("livello") not in (1, 2, 3):
                raise ValueError(dove + ": servono 'domanda' e 'livello' (1, 2 o 3)")
            g = q.get("giusta")
            if tipo in PULSANTE and (not isinstance(g, str) or len(q.get("sbagliate", [])) != 3):
                raise ValueError(dove + ": serve 'giusta' (testo) e 3 risposte 'sbagliate'")
            if tipo == "verofalso" and not isinstance(g, bool):
                raise ValueError(dove + ": 'giusta' deve essere true o false")
            if tipo == "stima" and (isinstance(g, bool) or not isinstance(g, (int, float))):
                raise ValueError(dove + ": 'giusta' deve essere un numero")
    for q in dati.get("immagine", []) + dati.get("suono", []):
        if not MEDIA.esiste(q.get("file")):
            raise ValueError("manca il file " + str(q.get("file")) + " (hai caricato anche media.zip?)")
    prove.genera(dati,MEDIA)
    return dati


# ---------------------------------------------------------------- immagini, suoni e video
class Media:
    """Materiale di media.zip. Gli indirizzi sono casuali: non svelano la risposta."""
    TIPI = {"webp": "image/webp", "svg": "image/svg+xml", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
            "gif": "image/gif", "mp3": "audio/mpeg", "m4a": "audio/mp4", "wav": "audio/wav", "ogg": "audio/ogg",
            "mp4": "video/mp4", "webm": "video/webm"}

    def __init__(self):
        self.sale, self.indice, self.zip = secrets.token_hex(8), {}, {}
        p = os.path.join(QUI, "media.zip")
        if os.path.exists(p):
            with zipfile.ZipFile(p) as z:
                self.zip = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}

    def esiste(self, f):
        return f in self.zip

    def url(self, f):
        k = hashlib.sha256((self.sale + f).encode()).hexdigest()[:20]
        self.indice[k] = f
        return "/m/" + k

    def leggi(self, k):
        f = self.indice.get(k)
        if not f:
            return None, None
        tipo = self.TIPI.get(f.rsplit(".", 1)[-1].lower(), "application/octet-stream")
        return self.zip[f], tipo


MEDIA = Media()
def numero(x):
    """12345.5 -> 12.345,5"""
    x = round(float(x), 1)
    s = "{:,.1f}".format(x)
    if s.endswith(".0"):
        s = s[:-2]
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


# ---------------------------------------------------------------- QR code
def qr_matrice(testo):
    dati = testo.encode("utf-8")
    ver, nd, ne = next((v, d, e) for v, d, e in
                       ((1, 19, 7), (2, 34, 10), (3, 55, 15), (4, 80, 20)) if len(dati) <= d - 2)
    bit = "0100" + format(len(dati), "08b") + "".join(format(b, "08b") for b in dati)
    bit += "0" * min(4, nd * 8 - len(bit))
    bit += "0" * (-len(bit) % 8)
    cw = [int(bit[i:i + 8], 2) for i in range(0, len(bit), 8)]
    for i in range(nd - len(cw)):
        cw.append(0xEC if i % 2 == 0 else 0x11)
    esp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        esp[i] = x; log[x] = i
        x <<= 1
        if x & 256: x ^= 0x11D
    for i in range(255, 512): esp[i] = esp[i - 255]
    mul = lambda a, b: 0 if not a or not b else esp[log[a] + log[b]]
    gen = [1]
    for i in range(ne):
        nuovo = gen + [0]
        for j, g in enumerate(gen): nuovo[j + 1] ^= mul(g, esp[i])
        gen = nuovo
    resto = cw + [0] * ne
    for i in range(nd):
        c = resto[i]
        for j, g in enumerate(gen): resto[i + j] ^= mul(g, c)
    flusso = "".join(format(b, "08b") for b in cw + resto[nd:]) + "0" * 7
    n = 17 + 4 * ver
    m = [[None] * n for _ in range(n)]
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= r0 + r < n and 0 <= c0 + c < n:
                    m[r0 + r][c0 + c] = int(0 <= r <= 6 and 0 <= c <= 6 and
                        (r in (0, 6) or c in (0, 6) or (2 <= r <= 4 and 2 <= c <= 4)))
    for i in range(8, n - 8): m[6][i] = m[i][6] = int(i % 2 == 0)
    if ver > 1:
        p = n - 7
        for r in range(-2, 3):
            for c in range(-2, 3): m[p + r][p + c] = int(max(abs(r), abs(c)) != 1)
    fmt = 0b01000 << 10                       # correzione L, maschera 0
    v = fmt
    for i in range(14, 9, -1):
        if v >> i & 1: v ^= 0x537 << (i - 10)
    fmt = (fmt | v) ^ 0x5412
    f = lambda i: fmt >> i & 1
    for i in range(6): m[i][8] = f(i)
    m[7][8], m[8][8], m[8][7] = f(6), f(7), f(8)
    for i in range(9, 15): m[8][14 - i] = f(i)
    for i in range(8): m[8][n - 1 - i] = f(i)
    for i in range(8, 15): m[n - 15 + i][8] = f(i)
    m[n - 8][8] = 1
    k, su, c = 0, True, n - 1
    while c > 0:
        if c == 6: c -= 1
        for r in (range(n - 1, -1, -1) if su else range(n)):
            for cc in (c, c - 1):
                if m[r][cc] is None:
                    m[r][cc] = int(flusso[k]) ^ int((r + cc) % 2 == 0)
                    k += 1
        su = not su
        c -= 2
    return m


def qr_svg(testo):
    m = qr_matrice(testo)
    n = len(m) + 8
    d = "".join("M%d %dh1v1h-1z" % (c + 4, r + 4) for r, riga in enumerate(m) for c, v in enumerate(riga) if v)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" shape-rendering="crispEdges">'
            '<path fill="#fff" d="M0 0h%dv%dH0z"/><path fill="#000" d="%s"/></svg>' % (n, n, n, n, d))


# ---------------------------------------------------------------- gioco
class Errore(Exception):
    pass


class Base:
    def __init__(self, domande):
        self.lock = threading.RLock()
        self.cambio = threading.Condition(self.lock)
        self.vista = time.monotonic()
        self.chiave_tv, self.chiusa = secrets.token_urlsafe(16), False
        self.domande = domande
        self.usate = {t: set() for t in TIPI}
        self.giocatori = {}          # token -> dict
        self.coppie = {}             # id -> dict
        self.prossimo = 1
        self.capo = None
        self.titolo = "Quiz Show"
        self.cfg = {"n": 15, "livello": "famiglia", "tipi": [t for t in TIPI if domande.get(t)], "modo": "coppie", "tutorial": True, "selezione":"classica","temi":[]}
        self.pausa = False
        self.da_presentare, self.presentate, self.spiegate = [], set(), set()
        self.robot, self.umano, self.piano = {}, None, (None, {})
        self.lobby()

    # -- demo: giocatori finti
    def prepara_demo(self):
        """Tre coppie finte; il primo telefono e' di chi guarda, che puo' anche giocare."""
        for nc, nomi in (("La tua coppia", ("Tu", "Anna")), ("I Fulmini", ("Luca", "Sara")), ("Volpi", ("Gino", "Marta"))):
            cid = None
            for n in nomi:
                t = self.entra({"nome": n, "coppia": cid, "nome_coppia": nc})["token"]
                cid = self.giocatori[t]["coppia"]
                self.robot[t] = True
                self.umano = self.umano or t
        self.cfg["n"], self.cfg["tutorial"] = 10, False
        self.inizia()
        return self.umano

    def muovi_robot(self):
        ora = time.monotonic()
        for t in self.robot:
            if t in self.giocatori and t != self.umano:
                self.giocatori[t]["visto"] = ora
        if self.fase not in ("domanda", "prenotato"):
            return False
        tipo = self.q["tipo"]
        passo = (self.i, self.fase, len(self.q["bloccate"]))
        if self.piano[0] != passo:
            attese = {}
            for t in self.robot:
                if self.fase == "prenotato":
                    a = 6 if t == self.umano else random.uniform(1.8, 3)
                elif tipo in PULSANTE and tipo != "prenota":
                    a = 20 if t == self.umano else random.uniform(7, 20)
                elif tipo == "prenota":
                    a = 9 if t == self.umano else random.uniform(3.5, 9)
                elif tipo == "verofalso":
                    a = 9 if t == self.umano else random.uniform(2, 7)
                else:
                    a = 18 if t == self.umano else random.uniform(4, 11)
                attese[t] = ora + a
            self.piano = (passo, attese)
        for t, quando in list(self.piano[1].items()):
            if ora < quando or t not in self.giocatori:
                continue
            del self.piano[1][t]
            g = self.q["d"]["giusta"]
            if self.fase == "prenotato":
                if self.q["chi"] != t:
                    continue
                self.rispondi(t, g if random.random() < .65 else random.choice(self.q["d"]["sbagliate"]))
            elif tipo in PULSANTE:
                self.prenota(t)
            elif tipo == "verofalso":
                self.rispondi(t, g if random.random() < .7 else not g)
            elif self.q["d"].get("anno"):
                self.rispondi(t, g + random.randint(-40, 40))
            else:
                self.rispondi(t, max(1, round(g * random.uniform(.7, 1.3))))
            return True
        return False

    def lobby(self):
        self.fase, self.fine, self.durata = "lobby", None, 0
        self.stop=False
        self.scaletta, self.i, self.q = [], -1, None

    # -- utilita'
    def _id(self):
        self.prossimo += 1
        return self.prossimo

    def online(self, g):
        return time.monotonic() - g["visto"] < 25

    def membri(self, cid):
        return [g for g in self.giocatori.values() if g["coppia"] == cid]

    def attive(self):
        return [c for c in self.coppie if self.membri(c)]

    def scade(self, sec):
        self.durata, self.fine = sec, time.monotonic() + sec

    def pulisci(self):
        for c in [c for c in self.coppie if not self.membri(c)]:
            del self.coppie[c]

    # -- ingresso
    def entra(self, d):
        nome = " ".join(str(d.get("nome", "")).split())[:14]
        if not nome:
            raise Errore("Scrivi il tuo nome")
        cid = d.get("coppia")
        if not self.giocatori and d.get("modo") in ("coppie", "singoli"):
            self.cfg["modo"] = d["modo"]
        singoli = self.cfg["modo"] == "singoli"
        if singoli:
            cid = None
        if cid:
            if cid not in self.coppie:
                raise Errore("Questa coppia non c'è più")
            if len(self.membri(cid)) >= 2:
                raise Errore("Questa coppia è già completa")
        else:
            nc = nome if singoli else " ".join(str(d.get("nome_coppia", "")).split())[:18]
            if not nc:
                raise Errore("Scrivi il nome della coppia")
            if any(c["nome"].lower() == nc.lower() for c in self.coppie.values()):
                raise Errore("Nome già preso: scegline un altro" if singoli else "Nome già preso: scegli la coppia dall'elenco o cambia nome")
            massimo = MAX_SINGOLI if singoli else MAX_COPPIE
            if len(self.coppie) >= massimo:
                raise Errore("Ci sono già %d %s" % (massimo, "giocatori" if singoli else "coppie"))
            cid = self.nuova_squadra(nc)
        volto=d.get('volto')
        if type(volto)!=int or not 1<=volto<=17:
            usati={x.get('volto') for x in self.giocatori.values()}
            volto=next((x for x in range(1,18) if x not in usati),1+len(self.giocatori)%17)
        tok = secrets.token_urlsafe(16)
        self.giocatori[tok] = {"volto":volto,"id": self._id(), "nome": nome, "coppia": cid,
                               "visto": time.monotonic(), "prenotate": 0}
        if not self.capo:
            self.capo = tok
        return {"token": tok}

    def nuova_squadra(self, nome):
        usati = {c["colore"] for c in self.coppie.values()}
        cid = self._id()
        self.coppie[cid] = {"id": cid, "nome": nome, "punti": 0, "delta": 0, "intese": 0,
                            "colore": next(c for c in COLORI if c not in usati)}
        return cid

    def cambia_modo(self, modo):
        if modo == "singoli" and self.cfg["modo"] != modo:
            if len(self.giocatori) > MAX_SINGOLI:
                raise Errore("Da soli si gioca al massimo in %d" % MAX_SINGOLI)
            viste, nomi = set(), set()
            for g in self.giocatori.values():       # ognuno diventa una squadra con il suo nome
                if g["coppia"] in viste:
                    g["coppia"] = self.nuova_squadra(g["nome"])
                viste.add(g["coppia"])
                n, k = g["nome"], 2
                while n.lower() in nomi:
                    n, k = "%s %d" % (g["nome"], k), k + 1
                nomi.add(n.lower())
                self.coppie[g["coppia"]]["nome"] = n
        self.cfg["modo"] = modo

    def togli(self, tok):
        self.giocatori.pop(tok, None)
        if self.capo == tok:
            self.capo = next(iter(self.giocatori), None)
        if not self.giocatori:                # usciti tutti: si torna alla sala d'attesa
            self.lobby()
        if self.fase == "lobby":
            self.pulisci()
        elif self.fase=="categoria" and not self.membri(self.sceglie):
            self.pesca(random.choice(list(self.mazzi)))
        elif self.fase == "prenotato" and self.q["chi"] == tok:
            self.sbagliata()                  # se ne va chi doveva rispondere: nessuna penalita'

    # -- partita
    def minimo(self):
        return 1 if self.cfg["modo"] == "singoli" else 2

    def disponibili(self):
        livelli=LIVELLI[self.cfg["livello"]]
        for t in self.cfg["tipi"]:
            for i,q in enumerate(self.domande[t]):
                if q["livello"] in livelli:
                    yield t,i,q.get("categoria","cultura")

    def conteggi(self):
        n={c:0 for c in TEMI}
        for t,i,c in self.disponibili(): n[c]+=1
        return {c:n[c] for c in n if n[c]}

    def inizia(self):
        if len(self.attive()) < self.minimo():
            raise Errore("Servono almeno 2 coppie")
        scelta=self.cfg["selezione"]
        self.mazzi={}
        for t,i,c in self.disponibili():
            if scelta=="personalizzata" and c not in self.cfg["temi"]:continue
            gruppo=c if scelta=="turno" else "*"
            self.mazzi.setdefault(gruppo,{}).setdefault(t,[]).append(i)
        if not self.mazzi:raise Errore("Scegli una categoria disponibile")
        for mazzo in self.mazzi.values():
            for t,indici in mazzo.items():
                random.shuffle(indici)
                indici.sort(key=lambda i:i not in self.usate[t])
        totale=sum(len(v) for m in self.mazzi.values() for v in m.values())
        self.scaletta=[None]*min(totale,self.cfg["n"])
        self.giro_prove=[]
        self.rotazione=self.attive()
        self.pulisci()
        for c in self.coppie.values():c.update(punti=0,delta=0,intese=0)
        for g in self.giocatori.values():g["prenotate"]=0
        self.i, self.pausa, self.q = -1, False, None
        self.spiegate = set()
        if self.cfg["tutorial"]:
            self.slide, self.si = slide_tutorial(self), 0
            self.fase = "tutorial"
            return self.scade(90)
        self.presenta_tutti()

    def fine_tutorial(self):
        self.cfg["tutorial"] = False                 # le regole sono spiegate: nella rivincita non si ripetono
        self.spiegate = set(self.cfg["tipi"])
        self.presenta_tutti()

    def presenta_tutti(self):
        if set(self.coppie) == self.presentate:      # rivincita: niente presentazioni
            return self.avanti()
        self.presentate = set(self.coppie)
        self.da_presentare = [None] + list(self.coppie)   # None = saluto iniziale
        self.fase = "presenta"
        self.scade(SEC["benvenuto"])

    def prossima_coppia(self):
        self.da_presentare.pop(0)
        while self.da_presentare and self.da_presentare[0] not in self.attive():
            self.da_presentare.pop(0)
        if self.da_presentare:
            self.scade(SEC["presenta"])
        else:
            self.avanti()

    def avanti(self):
        self.i += 1
        for c in self.coppie.values():
            c["delta"] = 0
        if self.i >= len(self.scaletta):
            self.fase, self.q = "suspense", None
            self.scade(SEC["suspense"])
            return
        self.q=None
        if self.cfg["selezione"]=="turno":
            for _ in range(len(self.rotazione)):
                cid=self.rotazione.pop(0)
                self.rotazione.append(cid)
                if self.membri(cid) and any(self.online(m) for m in self.membri(cid)):
                    self.estrazione=secrets.token_hex(6)
                    self.sceglie=cid
                    self.fase="categoria"
                    self.scade(15)
                    return
            return self.pesca(random.choice(list(self.mazzi)))
        self.pesca("*")

    def pesca(self,gruppo):
        mazzo=self.mazzi[gruppo]
        tipi=[t for t in mazzo if t not in self.giro_prove]
        if not tipi:
            self.giro_prove=[]
            tipi=list(mazzo)
        t=random.choice(tipi)
        self.giro_prove.append(t)
        k=mazzo[t].pop()
        if not mazzo[t]:del mazzo[t]
        if not mazzo:del self.mazzi[gruppo]
        self.scaletta[self.i]=(t,k)
        if len(self.usate[t]) >= len(self.domande[t]) - 1:
            self.usate[t].clear()
        self.usate[t].add(k)
        d = self.domande[t][k]
        self.q = {"tipo": t, "d": d, "risposte": {}, "bloccate": [], "chi": None, "resto": 0,
                  "righe": [], "vincitore": None}
        if t in PULSANTE:
            self.q.update(gara=secrets.token_hex(8),anticipi=[],partenza='lettura')
            op = [d["giusta"]] + list(d["sbagliate"])
            random.shuffle(op)
            self.q["opzioni"] = op
        self.q["media"] = self.prepara_media(d)
        self.fase = "intro"
        self.q["prima"] = t not in self.spiegate          # la prima volta il conduttore spiega le regole
        self.spiegate.add(t)
        self.scade(SEC["regole"] if self.q["prima"] else SEC["intro"])

    @staticmethod
    def prepara_media(d):
        m = {}
        if d.get("file"):
            g = ("suono" if d["file"].startswith("suoni/") else "foto")
            m = {"g": g, "u": MEDIA.url(d["file"])}
            if g == "foto":
                m["e"] = d.get("effetto") or random.choice(("sfocata", "puzzle", "zoom"))
                m["s"] = random.randrange(10 ** 6)
        if d.get("figura"): m["fig"] = MEDIA.url(d["figura"])
        if d.get("figure"): m["figure"] = [MEDIA.url(f) for f in d["figure"]]
        if d.get("indizi"): m["indizi"] = d["indizi"]
        return m

    @property
    def molt(self):
        return 2 if self.i == len(self.scaletta) - 1 else 1

    def dai(self, cid, p):
        c = self.coppie.get(cid)
        if c:
            nuovo = max(0, c["punti"] + p)
            c["delta"] += nuovo - c["punti"]
            c["punti"] = nuovo

    def esito(self):
        self.fase = "esito"
        self.scade(SEC["esito"])

    def prenota(self, tok):
        g = self.giocatori[tok]
        if self.fase != "domanda" or self.q["tipo"] not in PULSANTE or g["coppia"] in self.q["bloccate"]:
            return
        if self.q.get('gara') and (self.q['partenza']!='via' or g['id'] in self.q['anticipi']):return
        self.q["resto"] = self.fine - time.monotonic()
        self.q["chi"] = tok
        self.fase = "prenotato"
        self.scade(SEC["rispondi"])

    def sbagliata(self):
        tok, self.q["chi"] = self.q["chi"], None
        g = self.giocatori.get(tok)
        if g:
            self.dai(g["coppia"], -PENALITA * self.molt)
            self.q["bloccate"].append(g["coppia"])
        if all(c in self.q["bloccate"] for c in self.attive()):
            return self.esito()
        self.fase = "domanda"
        self.scade(max(8, self.q["resto"]))

    def rispondi(self, tok, val):
        g, q = self.giocatori[tok], self.q
        if self.fase == "prenotato":
            if q["chi"] != tok or val not in q["opzioni"]:
                return
            if val == q["d"]["giusta"]:
                p = PUNTI_PRENOTA
                if q["tipo"] != "prenota":          # prima si indovina, piu' punti si fanno
                    f = q["resto"] / SEC[q["tipo"]]
                    p = 150 if f > .66 else 100 if f > .33 else 50
                self.dai(g["coppia"], p * self.molt)
                g["prenotate"] += 1
                q["vincitore"] = tok
                self.esito()
            else:
                self.sbagliata()
            return
        if self.fase != "domanda" or q["tipo"] in PULSANTE or tok in q["risposte"]:
            return
        if q["tipo"] == "verofalso":
            if not isinstance(val, bool):
                return
        else:
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not 0 <= val <= 1e12:
                raise Errore("Scrivi un numero")
        q["risposte"][tok] = (val, max(0.0, self.fine - time.monotonic()) / self.durata)
        self.forse_chiudi()

    def forse_chiudi(self):
        r = self.q["risposte"]
        attesi = [t for t, g in self.giocatori.items() if self.online(g)]
        if r and all(t in r for t in attesi):
            self.chiudi()

    def chiudi(self):
        q = self.q
        ok = q["d"]["giusta"]
        if q["tipo"] == "verofalso":
            for cid in self.attive():
                toks = [t for t, g in self.giocatori.items() if g["coppia"] == cid]
                p, giuste = 0, 0
                for t in toks:
                    if t in q["risposte"] and q["risposte"][t][0] == ok:
                        giuste += 1
                        p += 50 + round(q["risposte"][t][1] * 5) * 10
                if len(toks) == 1 and self.cfg["modo"] == "coppie":
                    p *= 2                    # chi gioca da solo vale per due
                elif giuste == 2:
                    p += BONUS_INTESA
                    self.coppie[cid]["intese"] += 1
                self.dai(cid, p * self.molt)
        elif q["tipo"] in ("stima","prezzo"):
            righe = []
            for cid in self.attive():
                v = [q["risposte"][t][0] for t, g in self.giocatori.items()
                     if g["coppia"] == cid and t in q["risposte"]]
                if v:
                    media = round(sum(v) / len(v), 1)
                    righe.append({"cid": cid, "media": media, "valori": v, "dist": abs(media - ok)})
            righe.sort(key=lambda r: r["dist"])
            solo = len(self.attive()) == 1
            for r in righe:
                if solo:                            # partita in solitaria: conta quanto ci si avvicina
                    if q["d"].get("anno"): s = 0 if r["dist"] <= 2 else 1 if r["dist"] <= 10 else 2 if r["dist"] <= 25 else 3
                    else: s = next((i for i, x in enumerate((.05, .15, .3)) if r["dist"] <= x * max(ok, 1)), 3)
                    r["primo"] = s == 0
                    if s < 3: self.dai(r["cid"], (PUNTI_STIMA[s] + (BONUS_CENTRO if r["dist"] == 0 else 0)) * self.molt)
                    continue
                pos = sum(1 for x in righe if x["dist"] < r["dist"])
                r["primo"] = pos == 0
                # con piu' coppie in gara l'ultimo posto non prende punti
                if pos < len(PUNTI_STIMA) and (pos == 0 or pos < len(self.attive()) - 1):
                    p = PUNTI_STIMA[pos] + (BONUS_CENTRO if r["dist"] == 0 else 0)
                    self.dai(r["cid"], p * self.molt)
            q["righe"] = righe
        self.esito()

    def tick(self):
        # se il telefono di chi comanda sparisce, il comando passa a un altro
        capo = self.giocatori.get(self.capo)
        if not capo or time.monotonic() - capo["visto"] > 25:
            vivo = next((t for t, g in self.giocatori.items() if self.online(g)), None)
            if vivo:
                self.capo = vivo
        if self.fase == "domanda" and self.q["tipo"] not in PULSANTE:
            self.forse_chiudi()
        if self.fine is None or time.monotonic() < self.fine:
            return
        if self.fase=="categoria":
            self.pesca(random.choice(list(self.mazzi)))
        elif self.fase == "tutorial":
            self.si += 1
            if self.si < len(self.slide):
                self.scade(90)
            else:
                self.fine_tutorial()
        elif self.fase == "presenta":
            self.prossima_coppia()
        elif self.fase == "suspense":
            self.fase, self.fine = "finale", None
        elif self.fase == "intro":
            self.fase = "domanda"
            self.scade(45 if self.q.get('gara') and not self.robot else SEC[self.q["tipo"]])
            if self.robot and self.q.get('gara'): self.q.update(partenza='via',via='demo')
        elif self.fase == "domanda":
            if self.q.get('partenza')=='lettura':
                self.q['partenza']='conto'
                self.scade(3)
            elif self.q.get('partenza')=='conto':
                self.q.update(partenza='via',via=secrets.token_hex(8))
                self.scade(SEC[self.q['tipo']])
                if not any(g['id'] not in self.q['anticipi'] for g in self.giocatori.values()):self.esito()
            else:self.esito() if self.q["tipo"] in PULSANTE else self.chiudi()
        elif self.fase == "prenotato":
            self.sbagliata()
        elif self.fase == "esito" and not self.pausa:
            self.avanti()

    def azione(self, tok, d):
        a = d.get("a")
        if a == "tutorial_finito":
            if d.get("chiave") != self.chiave_tv: raise Errore("Comando non consentito")
            if self.fase == "tutorial" and d.get("si") == self.si and not getattr(self,"stop",False): self.scade(0)
            return {}
        if a == "entra":
            if tok in self.giocatori: return {"token": tok}
            if self.fase != "lobby": raise Errore("Attendi il ritorno in sala")
            return self.entra(d)
        if a == "tv_sala":
            if d.get("chiave") != self.chiave_tv:
                raise Errore("Comando non consentito")
            self.pausa = False
            self.lobby()
            self.pulisci()
            for c in self.coppie.values():
                c.update(punti=0, delta=0)
            return {}
        if tok not in self.giocatori:
            raise Errore("Rientra nel gioco")
        if a=="categoria":
            if self.fase!="categoria" or d.get("turno")!=self.estrazione or time.monotonic()>=self.fine:
                raise Errore("Scelta già conclusa")
            if self.giocatori[tok]["coppia"]!=self.sceglie:raise Errore("Non è il tuo turno")
            if d.get("tema") not in self.mazzi:raise Errore("Categoria non disponibile")
            self.pesca(d["tema"])
        elif a == "prenota":
            self.prenota(tok)
        elif a == "rispondi":
            self.rispondi(tok, d.get("v"))
        elif a == "esci":
            self.togli(tok)
        elif tok != self.capo:
            raise Errore("Solo chi guida la partita può farlo")
        elif a == "config" and self.fase in ("lobby", "finale"):
            if "titolo" in d:
                nome=d["titolo"]
                if self.fase!="lobby" or not isinstance(nome,str):raise Errore("Modifica il nome nella sala di attesa")
                nome=" ".join(nome.split())
                if not 1<=len(nome)<=32 or not any(c.isalnum() for c in nome):
                    raise Errore("Scrivi un nome valido di massimo 32 caratteri")
                self.titolo=nome
            if d.get("selezione") in ("classica","personalizzata","turno"):
                self.cfg["selezione"]=d["selezione"]
            if d.get("tema") in TEMI:
                t=d["tema"]
                if t in self.cfg["temi"]:self.cfg["temi"].remove(t)
                elif t in self.conteggi():self.cfg["temi"].append(t)
            if d.get("n") in (10, 15, 20, 30): self.cfg["n"] = d["n"]
            if d.get("livello") in LIVELLI: self.cfg["livello"] = d["livello"]
            if isinstance(d.get("tipi"), list):
                t = [x for x in TIPI if x in d["tipi"] and self.domande.get(x)]
                if t: self.cfg["tipi"] = t
            if "tipi" in d or "livello" in d:
                disponibili=self.conteggi()
                self.cfg["temi"]=[c for c in self.cfg["temi"] if c in disponibili]
            if isinstance(d.get("tutorial"), bool): self.cfg["tutorial"] = d["tutorial"]
            if d.get("modo") in ("coppie", "singoli") and self.fase == "lobby": self.cambia_modo(d["modo"])
        elif a == "inizia" and self.fase in ("lobby", "finale"):
            self.inizia()
        elif a == "salta" and self.fase == "tutorial":
            self.fine_tutorial()
        elif a == "avanti" and self.fase == "tutorial":
            self.scade(0)
        elif a == "salta" and self.fase == "presenta":
            self.avanti()
        elif a == "salta" and self.fase == "intro":
            self.scade(0)
        elif a == "avanti" and self.fase == "esito":
            self.pausa = False
            self.avanti()
        elif a == "pausa" and self.fase == "esito":
            self.pausa = not self.pausa
            if not self.pausa: self.scade(4)
        elif a == "termina" and self.fase == "esito":
            self.i = len(self.scaletta)
            self.avanti()
        elif a == "sala" and self.fase == "finale":
            self.lobby()
            self.pulisci()
        elif a == "rimuovi" and self.fase == "lobby":
            for t, g in list(self.giocatori.items()):
                if g["id"] == d.get("id") and t != tok: self.togli(t)
        return {}

    # -- cosa vede ciascuno
    def comune(self):
        s = {"titoloEvento":self.titolo, "fase": self.fase, "resta": 0, "durata": self.durata, "pausa": self.pausa, "singoli": self.cfg["modo"] == "singoli"}
        if self.fine is not None:
            s["resta"] = max(0, int((self.fine - time.monotonic()) * 1000))
        if self.q:
            s["tema"]=TEMI[self.q["d"].get("categoria","cultura")]
            s.update(tipo=self.q["tipo"], num=self.i + 1, tot=len(self.scaletta), doppia=self.molt == 2,
                     pulsante=self.q["tipo"] in PULSANTE)
        if self.fase=="categoria":
            s.update(num=self.i+1,tot=len(self.scaletta),sceglie=self.coppie[self.sceglie]["nome"],
                     opzioniTemi={k:v for k,v in TEMI.items() if k in self.mazzi})
        return s

    def risposta_testo(self):
        d = self.q["d"]
        if self.q["tipo"] == "verofalso": return "Vero" if d["giusta"] else "Falso"
        if self.q["tipo"] in ("stima","prezzo"):
            n = str(d["giusta"]) if d.get("anno") else numero(d["giusta"])
            return (n + " " + d.get("unita", "")).strip()
        return d["giusta"]

    def vista_tv(self):
        s = self.comune()
        q = self.q
        s["coppie"] = [{
            "id": c["id"], "nome": c["nome"], "colore": c["colore"], "punti": c["punti"], "delta": c["delta"],
            "bloccata": bool(q and self.fase != "esito" and c["id"] in q["bloccate"]),
            "membri": [{"look":g.get("look",[0]*5),"volto":g["volto"],"nome": g["nome"], "online": self.online(g),
                        "fatto": bool(q and (t in q["risposte"] or q["chi"] == t))}
                       for t, g in self.giocatori.items() if g["coppia"] == c["id"]]
        } for c in self.coppie.values()]
        capo = self.giocatori.get(self.capo)
        s["capo"] = capo["nome"] if capo else None
        if self.fase == "tutorial":
            s["slide"], s["si"], s["sn"] = self.slide[self.si], self.si, len(self.slide)
        if self.fase == "presenta":
            s["presenta"], s["mancano"] = self.da_presentare[0], self.da_presentare[1:]
        if q:
            s["prima"], s["totale"] = q["prima"], SEC[q["tipo"]]
            m = q["media"]
            if self.fase == "intro":
                s["precarica"] = [m.get("g"), [x for x in [m.get("u"), m.get("fig")] + m.get("figure", []) if x]]
            elif m:
                s["media"] = {k: v for k, v in m.items() if k != "fig" or self.fase == "esito"}
        if q and self.fase != "intro":
            s["domanda"] = q["d"]["domanda"]
            if q["tipo"] in PULSANTE and (self.fase == "prenotato" or q["bloccate"]) and self.fase != "esito":
                s["opzioni"] = q["opzioni"]
            if q["chi"] in self.giocatori:
                g = self.giocatori[q["chi"]]
                s["chi"] = {"nome": g["nome"], "coppia": g["coppia"]}
        if self.fase == "esito":
            s["risposta"], s["nota"] = self.risposta_testo(), q["d"].get("nota", "")
            f = str if q["d"].get("anno") else numero
            def anno(x): return ("%g" % x if x < 1e6 else numero(x)).replace(".", ",") if q["d"].get("anno") else f(x)
            s["righe"] = [{"cid": r["cid"], "media": anno(r["media"]), "valori": [anno(v) for v in r["valori"]],
                           "primo": r["primo"]} for r in q["righe"]]
            v = self.giocatori.get(q["vincitore"])
            s["vincitore"] = v["nome"] if v else None
        if self.fase == "finale":
            s["premi"] = []
            record=max([g.get('centri',0) for g in self.giocatori.values()] or [0])
            if record:s['premi'].append(['Mira infallibile · '+str(record),', '.join(g['nome'] for g in self.giocatori.values() if g.get('centri')==record)])
            top = max([g["prenotate"] for g in self.giocatori.values()] or [0])
            if top:
                s["premi"].append(["Dito più veloce", ", ".join(g["nome"] for g in self.giocatori.values() if g["prenotate"] == top)])
            top = max([c["intese"] for c in self.coppie.values()] or [0])
            if top:
                s["premi"].append(["Coppia più in sintonia", ", ".join(c["nome"] for c in self.coppie.values() if c["intese"] == top)])
        if self.fase not in ("domanda","tutorial"):
            s["battuta"]=voce.frase(s,0)
        return s

    def vista_telefono(self, tok):
        g = self.giocatori.get(tok)
        s = self.comune()
        if not g:
            return {"titoloEvento":self.titolo, "fuori": True, "fase": self.fase, "resta": 0, "vuota": not self.giocatori, "singoli": self.cfg["modo"] == "singoli", "coppie": [
                {"id": c["id"], "nome": c["nome"], "colore": c["colore"], "membri": [m["nome"] for m in self.membri(c["id"])]}
                for c in self.coppie.values()]}
        g["visto"] = time.monotonic()
        c, q = self.coppie[g["coppia"]], self.q
        s.update(nome=g["nome"], coppia=c["nome"], colore=c["colore"], punti=c["punti"], capo=tok == self.capo)
        s["compagno"] = next((m["nome"] for m in self.membri(c["id"]) if m is not g), None)
        if self.fase in ("lobby", "finale"):
            s["cfg"] = self.cfg
            s["etichette"]=TEMI
            s["conteggi"]=self.conteggi()
            s["pronte"], s["minimo"] = len(self.attive()), self.minimo()
            s["tipi"] = [t for t in TIPI if self.domande.get(t)]
            guida = self.giocatori.get(self.capo)
            s["guida"] = guida["nome"] if guida else ""
            if s["capo"] and self.fase == "lobby":
                s["altri"] = [{"id": x["id"], "nome": x["nome"]} for t, x in self.giocatori.items() if t != tok]
            if self.fase == "finale":
                s["posto"] = 1 + sum(1 for x in self.coppie.values() if x["punti"] > c["punti"])
        elif self.fase=="categoria":
            s["tocca"]=g["coppia"]==self.sceglie
            if s["tocca"]:s["turno"]=self.estrazione
        elif self.fase == "tutorial":
            s["titolo"], s["si"], s["sn"] = self.slide[self.si]["titolo"], self.si, len(self.slide)
        elif self.fase == "presenta":
            s["tocca"] = self.da_presentare[0] == c["id"]
        elif self.fase == "intro":
            s["prima"] = q["prima"]
        elif self.fase in ("domanda", "prenotato"):
            s["bloccato"] = c["id"] in q["bloccate"]
            s["fatto"] = tok in q["risposte"]
            if s["fatto"]:
                v = q["risposte"][tok][0]
                s["mia"] = ("Vero" if v else "Falso") if isinstance(v, bool) else ("%g" % v if q["d"].get("anno") else numero(v))
            if q["tipo"] in ("stima","prezzo"): s["unita"] = q["d"].get("unita", "")
            if self.fase == "prenotato":
                s["tocca"] = q["chi"] == tok
                x = self.giocatori.get(q["chi"])
                s["chi"] = x["nome"] if x else ""
                if s["tocca"]: s["opzioni"] = q["opzioni"]
        elif self.fase == "esito":
            s["delta"], s["risposta"] = c["delta"], self.risposta_testo()
        return s



# ---------------------------------------------------------------- tutorial
TESTI_PROVE = {
    "prenota": ("Prenota!", "1f534", ["Leggete la domanda sullo schermo.",
        "Il primo che preme il pulsante rosso sceglie tra quattro risposte.",
        "Giusta: +100 punti. Sbagliata: −50, e possono provarci gli altri."]),
    "verofalso": ("Vero o falso", "2705", ["Rispondono tutti, ognuno dal proprio telefono.",
        "Da 50 a 100 punti: più siete veloci, più punti fate."]),
    "stima": ("Stima", "1f522", ["Scrivete un numero sul telefono.",
        "Chi si avvicina di più prende 150 punti, il secondo 75, il terzo 40.",
        "Numero esatto: +50 di bonus!"]),
    "immagine": ("Immagine misteriosa", "1f5bc-fe0f", ["Un'immagine nascosta si svela piano piano: sfocata, a puzzle o ingrandita.",
        "Premete il pulsante appena la riconoscete e scegliete la risposta."]),
    "suono": ("Che suono è?", "1f50a", ["Dalla TV esce il verso di un animale o un rumore.",
        "Premete il pulsante appena lo riconoscete e scegliete la risposta."]),
    "film": ("Indovina il film", "1f3ac", ["Tre figure nascondono il titolo di un film.",
        "Premete il pulsante appena lo indovinate e scegliete la risposta."]),
    "chi": ("Chi sono?", "1f575-fe0f", ["Un personaggio famoso si racconta, un indizio alla volta.",
        "Gli indizi sono sempre più facili: premete il pulsante appena lo riconoscete."]),
}
VELOCI = "Prima indovinate, più punti: 150, 100 o 50. Sbagliata: −50."


def slide_tutorial(g):
    coppie, n = g.cfg["modo"] == "coppie", len(g.attive())
    guida = g.giocatori.get(g.capo, {}).get("nome", "Chi guida")
    s = [(g.titolo, "1f4fa", ["La TV è lo studio: qui vedete domande, risposte e classifica.",
          "Il telefono è il vostro pulsante: da lì prenotate e rispondete.",
          "Tenete la pagina del gioco aperta sul telefono fino alla fine."])]
    if coppie:
        s.append(("Si gioca in coppia", "1f465", ["Ogni squadra è formata da due giocatori, ognuno con il proprio telefono.",
                  "I punti vanno alla squadra: vince la coppia con più punti.",
                  "Chi è senza compagno gioca per la squadra da solo."]))
    elif n > 1:
        s.append(("Ognuno per sé", "1f9cd", ["Ogni giocatore usa il proprio telefono e ha il suo punteggio.",
                  "Nessuna squadra: vince chi alla fine ha più punti."]))
    else:
        s.append(("Sfida in solitaria", "1f3af", ["Giochi da solo contro il quiz.",
                  "Cerca di fare più punti possibile e batti il tuo record!"]))
    if g.cfg["selezione"]=="turno":
        s.append(("Scegli la categoria","1f4fa",["A turno scegliete la categoria sul telefono.",
                  "Avete 15 secondi, poi si procede a sorte. Tutti partecipano alla risposta."]))
    if any(t in PULSANTE for t in g.cfg['tipi']):
        s.append(('Tre jolly a squadra','1f3af',['Dopo la prenotazione scegli sul telefono. Ogni potere vale una volta.','Puoi dimezzare le opzioni, raddoppiare, proteggerti, aggiungere tempo o cambiare domanda se disponibile.']))
    if not g.robot and g.cfg['raffica']:s.append(('Raffica','1f3af',['Alla fine avete un minuto per rispondere sul telefono.','Venti punti per ogni risposta esatta, meno dieci per ogni errore. In coppia conta la prima risposta.']))
    if not g.robot and g.cfg['finalissima'] and len(g.attive())>1:s.append(('Finalissima','1f3af',['I primi due si sfidano su cinque domande. Puntate prima di ciascuna.','Chi indovina guadagna cento punti più la puntata. Altrimenti perde la puntata.']))
    for t in g.cfg["tipi"]:
        if not any(t in m for m in g.mazzi.values()):continue
        if t not in TESTI_PROVE:
            continue
        tit, ic, righe = TESTI_PROVE[t]
        righe = list(righe)
        if t in PULSANTE and t != "prenota":
            righe.append(VELOCI)
        if coppie and t in PULSANTE:
            righe.insert(2 if t == "prenota" else 1, "Basta che prema uno dei due: risponde per tutta la coppia.")
        if coppie and t == "verofalso":
            righe.append("Se indovinate tutti e due: +50 di bonus intesa!")
        if coppie and t == "stima":
            righe.insert(1, "Per la coppia conta la media dei due numeri.")
        if not coppie and n == 1 and t == "stima":
            righe[1:] = ["Più ti avvicini, più punti fai: fino a 150, più 50 se è esatto."]
        s.append((tit, ic, righe))
    s.append(("Punti e classifica", "1f3c6", ["Le prove si alternano fino all'ultima domanda: %d in tutto." % len(g.scaletta),
              "L'ultima domanda vale doppio!",
              "Alla fine: classifica, premio per il dito più veloce" + (" e per la coppia più in sintonia." if coppie else ".")]))
    s.append(("Comandi e uscita", "1f44b", ["%s guida la partita: dal telefono può andare avanti, mettere in pausa o terminare." % guida,
              "Per uscire si tocca Esci in alto sul telefono, due volte.",
              "Pronti? Buon divertimento!"]))
    return [{"titolo": a, "fig": MEDIA.url("figure/%s.webp" % b) if MEDIA.esiste("figure/%s.webp" % b) else None, "righe": c,
             "sec": max(7.0, 1.5 + 0.38 * len(" ".join([a] + c).split()))} for a, b, c in s]

# ---------------------------------------------------------------- partite
TESTI_PROVE.update({k:(v,'1f3af',[prove.regole[k]]) for k,v in prove.nomi.items()})
class Gioco(Base):
    speciali=('raffica','puntata','duello','verdetto','attesa')
    def __init__(self,d):
        super().__init__(d)
        self.cfg.update(raffica=True,finalissima=True)
        self.vol=[90,70,80]
        self.finalisti=[]
        self.prima=None
        self.commento=''
        self.stop=False

    def inizia(self):
        super().inizia()
        self.finalisti=[]
        self.prima=None
        self.commento=''
        self.stop=False
        for c in self.coppie.values():c['usati']=[]
        for g in self.giocatori.values():g['centri']=0

    def ordine(self):
        return sorted(self.coppie,key=lambda i:(i not in self.finalisti,-self.coppie[i]['punti']))

    def avanti(self):
        if not self.robot and self.i+1==len(self.scaletta):
            self.q=None
            for c in self.coppie.values():c['delta']=0
            if self.cfg['raffica']:
                self.fase='raffica'
                self.indici={i:0 for i in self.coppie}
                self.pool=[d for d in self.domande['verofalso'] if d['livello'] in LIVELLI[self.cfg['livello']]]
                random.shuffle(self.pool)
                return self.scade(60)
            return self.finale()
        super().avanti()

    def finale(self):
        ids=[i for i in self.ordine() if self.membri(i)]
        if len(ids)<2 or not self.cfg['finalissima']:return super().avanti()
        self.finalisti=ids[:2]
        pool=[q for i,q in enumerate(self.domande['prenota']) if i not in self.usate['prenota'] and q['livello'] in LIVELLI[self.cfg['livello']]]
        random.shuffle(pool)
        self.cinque=pool[:5]
        self.round=0
        self.punta()

    def punta(self):
        self.round+=1
        self.bet={}
        self.voti={}
        self.fase='puntata'
        self.sfida=self.cinque[self.round-1]
        self.op=[self.sfida['giusta']]+self.sfida['sbagliate']
        random.shuffle(self.op)
        for c in self.coppie.values():c['delta']=0
        self.scade(10)

    def tick(self):
        if self.stop:
            if self.capo not in self.giocatori or not self.online(self.giocatori[self.capo]):
                self.capo=next((k for k,g in self.giocatori.items() if self.online(g)),self.capo)
            return
        f=self.fase
        if f in self.speciali and time.monotonic()>=self.fine:
            if f=='attesa':
                self.fase='prenotato'
                if self.pending[0] not in self.giocatori:return self.sbagliata()
                return super().rispondi(*self.pending)
            if f=='raffica':return self.finale()
            if f=='puntata':
                self.fase='duello'
                return self.scade(15)
            if f=='duello':
                for i in self.finalisti:
                    p=self.bet.get(i,0)
                    self.dai(i,100+p if self.voti.get(i)==self.sfida['giusta'] else -p)
                self.fase='verdetto'
                return self.scade(6)
            if self.round<5:return self.punta()
            return super().avanti()
        super().tick()
        if f=='suspense' and self.fase=='finale' and not self.robot:
            try: archivio.registra(self.titolo,[self.coppie[i] for i in self.ordine()],self.finalisti)
            except OSError:print('Archivio non scrivibile')

    def pesca(self,gruppo):
        self.gruppo=gruppo
        super().pesca(gruppo)
        self.poteri=[]
        if self.q['tipo']=='memoria':self.scade(8)

    def dai(self,i,p):
        if self.q and self.q.get('chi') and 'doppio' in self.poteri and p>0:p*=2
        if self.q and 'scudo' in self.poteri and p<0:p=0
        super().dai(i,p)

    def sbagliata(self):
        super().sbagliata()
        self.poteri=[]

    def esito(self):
        super().esito()
        ids=self.ordine()
        if not ids:return
        i=ids[0]
        a=self.coppie[i]
        self.commento=''
        if len(ids)>1:
            gap=a['punti']-self.coppie[ids[1]]['punti']
            self.commento=('Sorpasso! Ora guida '+a['nome']+'!' if self.prima and self.prima!=i and gap else
              'Testa a testa, siamo pari!' if not gap else a['nome']+' avanti di '+str(gap)+' punti!' if self.i%2==0 else '')
            self.prima=i if gap else None
        for t,g in self.giocatori.items():
            if self.q['vincitore']==t or (self.q['tipo']=='verofalso' and self.q['risposte'].get(t,[None])[0]==self.q['d']['giusta']):
                g['centri']=g.get('centri',0)+1

    def jolly(self,c):
        if len(c['usati'])>=3:return []
        opts=['meta','doppio','scudo','tempo']
        if not self.poteri and not self.q['bloccate'] and self.gruppo in self.mazzi and sum(len(v) for m in self.mazzi.values() for v in m.values())>len(self.scaletta)-self.i-1:opts.append('cambio')
        return [v for v in opts if v not in c['usati']]

    def azione(self,t,d):
        a=d.get('a')
        if a=='letta':
            if d.get('chiave')!=self.chiave_tv:raise Errore('Comando non consentito')
            if not self.stop and self.fase=='domanda' and self.q.get('partenza')=='lettura' and d.get('gara')==self.q['gara']:
                self.q['partenza']='conto'
                self.scade(3)
            return {}
        if a=='tutorial_finito':return super().azione(t,d)
        if a=='recupera':
            for k,g in list(self.giocatori.items()):
                if g.get('pin') and g['pin']==d.get('pin'):
                    nuovo=secrets.token_urlsafe(24)
                    self.giocatori[nuovo]=self.giocatori.pop(k)
                    if self.capo==k:self.capo=nuovo
                    if self.q:
                        for campo in ('chi','vincitore'):
                            if self.q[campo]==k:self.q[campo]=nuovo
                        if k in self.q['risposte']:self.q['risposte'][nuovo]=self.q['risposte'].pop(k)
                    if self.fase=='attesa' and self.pending[0]==k:self.pending=(nuovo,self.pending[1])
                    g.pop('pin')
                    return dict(token=nuovo)
            raise Errore('Codice personale errato')
        if a=='tv_sala' and d.get('chiave')==self.chiave_tv:self.stop=False
        if t not in self.giocatori:return super().azione(t,d)
        g=self.giocatori[t]
        i=g['coppia']
        c=self.coppie[i]
        if t==self.capo:
            if a=='volume':
                if isinstance(d.get('v'),list) and len(d['v'])==3 and all(type(n)==int and 0<=n<=100 for n in d['v']):self.vol=d['v']
                return {}
            if a=='reset':return self.azione(t,dict(a='tv_sala',chiave=self.chiave_tv))
            if a=='pausa' and self.fine is not None:
                if self.stop:self.fine=time.monotonic()+self.residuo
                else:self.residuo=max(.01,self.fine-time.monotonic())
                self.stop=not self.stop
                return {}
            if a=='config' and self.fase in ('lobby','finale'):
                for key in ('raffica','finalissima'):
                    if type(d.get(key))==bool:self.cfg[key]=d[key]
        if a=='esci' and self.stop and self.fase in ('prenotato','categoria'):
            self.fine=time.monotonic()+self.residuo
            self.togli(t)
            if self.fine:self.residuo=max(.01,self.fine-time.monotonic())
            return {}
        if self.stop and a not in ('esci','tv_sala'):raise Errore('Partita in pausa')
        if a=='look' and self.fase=='lobby':
            return {}
        if a=='prenota' and self.fase in ('intro','domanda') and self.q.get('gara'):
            q=self.q
            if d.get('gara')!=q['gara'] or g['id'] in q['anticipi']:return {}
            if q['partenza']!='via' or not d.get('via'):
                q['anticipi'].append(g['id'])
                return {}
            if d['via']!=q['via']:return {}
        if a in ('potere','speciale','prenota','rispondi') and self.fine and time.monotonic()>=self.fine:return {}
        if a=='potere' and self.fase=='prenotato' and self.q['chi']==t:
            v=d.get('v')
            if v not in self.jolly(c):raise Errore('Jolly non disponibile')
            c['usati'].append(v)
            self.poteri.append(v)
            if v=='tempo':self.fine+=5;self.durata+=5
            if v=='cambio':self.pesca(self.gruppo)
            if v=='meta':self.q['nascoste']=random.sample(self.q['d']['sbagliate'],2)
            return {}
        if a=='rispondi' and self.fase=='prenotato' and self.q['chi']==t and d.get('v') in self.q['opzioni']:
            self.pending=t,d['v']
            self.fase='attesa'
            self.scade(1.6)
            return {}
        if a=='speciale':
            v=d.get('v')
            if self.fase=='raffica':
                k=self.indici[i]
                if k==d.get('n') and k<len(self.pool) and type(v)==bool:
                    ok=v==self.pool[k]['giusta']
                    self.dai(i,20 if ok else -10)
                    g['centri']+=int(ok)
                    self.indici[i]+=1
            elif i in self.finalisti and d.get('n')==getattr(self,'round',0):
                if self.fase=='puntata' and type(v)==int and 0<=v<=c['punti']:self.bet.setdefault(i,v)
                if self.fase=='duello' and v in self.op and i not in self.voti:
                    self.voti[i]=v
                    g['centri']+=int(v==self.sfida['giusta'])
            return {}
        return super().azione(t,d)

    def comune(self):
        s=super().comune()
        s.update(vol=self.vol,pausa=self.stop,finalisti=self.finalisti if self.fase!='lobby' else [])
        if self.fase in ('intro','domanda') and self.q.get('gara'):
            s.update(gara=self.q['gara'],partenza=self.q['partenza'],via=self.q.get('via'))
        if self.stop:s['resta']=int(self.residuo*1000)
        if self.fase=='intro' and self.q['tipo']=='memoria':s['sequenza']=self.q['d']['sequenza']
        if self.fase in ('duello','puntata','verdetto'):
            s.update(num=self.round,sfida='  •  '.join(self.coppie[i]['nome'] for i in self.finalisti))
            if self.fase=='duello':s.update(quesito=self.sfida['domanda'],scelte=self.op)
            if self.fase=='verdetto':s.update(soluzione=self.sfida['giusta'])
        if self.fase=='esito':s['commento']=self.commento
        return s

    def vista_telefono(self,t):
        s=super().vista_telefono(t)
        if t not in self.giocatori:return s
        g=self.giocatori[t]
        i=g['coppia']
        c=self.coppie[i]
        if s.get('gara'):s['anticipo']=g['id'] in self.q['anticipi']
        s.update(pin=g.setdefault('pin',secrets.token_hex(5)),look=g.get('look',[0]*5),centri=g.get('centri',0))
        if self.fase=='prenotato' and s['tocca']:
            s.update(poteri=self.jolly(c),rimasti=3-len(c['usati']),attivi=self.poteri)
            if 'meta' in self.poteri:s['opzioni']=[None if x in self.q['nascoste'] else x for x in s['opzioni']]
        if self.fase=='raffica':
            k=self.indici[i]
            s.update(num=k,quesito=self.pool[k]['domanda'] if k<len(self.pool) else '')
        if self.fase in ('puntata','duello'):
            s.update(ammesso=i in self.finalisti,inviato=i in (self.bet if self.fase=='puntata' else self.voti),posta=self.bet.get(i,0))
        if self.fase=='finale':
            s['posto']=1+sum((j in self.finalisti and i not in self.finalisti) or ((j in self.finalisti)==(i in self.finalisti) and self.coppie[j]['punti']>c['punti']) for j in self.coppie)
        return s

class Stanze:
    def __init__(self, domande):
        self.domande, self.lock, self.tutte = domande, threading.Lock(), {}
        self.chiuse = {}
        self.tutte.update(recupero.carica(Gioco,MEDIA))
        print("Sale recuperate:",len(self.tutte),flush=True)

    def crea(self, demo=False):
        with self.lock:
            if len(self.tutte) >= MAX_STANZE:
                raise Errore("Troppe partite aperte, riprova tra poco")
            while True:
                c = "".join(secrets.choice(LETTERE) for _ in range(4))
                if c not in self.tutte and c not in self.chiuse:
                    break
            g = Gioco(archivio.applica(self.domande,MEDIA,TEMI))
            r = {"codice": c, "chiave": g.chiave_tv}
            if demo:
                r["token"] = g.prepara_demo()
            self.tutte[c] = g
            self.checkpoint(c,g)
            return r

    def checkpoint(self,c,g):
        if g.fase=='intro' and getattr(g,'_stat',None)!=g.i:
            g._stat=g.i
            try:
                import resource
                print("Domanda",g.i+1,"di",len(g.scaletta),"picco RAM processo MiB",round(resource.getrusage(0).ru_maxrss/1024),flush=True)
            except ImportError:pass
        try: recupero.salva(c,g,MEDIA)
        except Exception as e: print("Checkpoint:",repr(e),flush=True)

    def chiudi(self, codice, chiave):
        g = self.trova(codice)
        if not g or chiave != g.chiave_tv:
            raise Errore("Comando non consentito")
        with self.lock:
            self.tutte.pop(str(codice).strip().upper(), None)
            self.chiuse[str(codice).strip().upper()] = time.monotonic()
        with g.lock:
            g.chiusa = True
            recupero.elimina(str(codice).strip().upper())
            g.cambio.notify_all()
        return {}

    def trova(self, codice):
        with self.lock:
            g = self.tutte.get(str(codice or "").strip().upper())
        if g:
            g.vista = time.monotonic()
        return g

    def orologio(self):
        while True:
            time.sleep(0.05)
            ora = time.monotonic()
            with self.lock:
                for c in [c for c, g in self.tutte.items() if ora - g.vista > SCADENZA_STANZA]:
                    del self.tutte[c]
                    recupero.elimina(c)
                self.chiuse = {c:t for c,t in self.chiuse.items() if ora-t < 86400}
                giochi = list(self.tutte.items())
            for c,g in giochi:
                with g.lock:
                    try:
                        prima = g.fase, g.fine, g.i, g.capo
                        if g.chiusa: continue
                        g.tick()
                        if (g.robot and g.muovi_robot()) or prima != (g.fase, g.fine, g.i, g.capo):
                            self.checkpoint(c,g)
                            g.cambio.notify_all()
                    except Exception as e:    # un errore non deve fermare le partite
                        print("Errore:", repr(e), flush=True)


# ---------------------------------------------------------------- web
class Web(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    timeout = 180
    stanze = None

    def log_message(self, *a):
        pass

    def manda(self, corpo, tipo="application/json; charset=utf-8", stato=200):
        if not isinstance(corpo, (str, bytes)):
            corpo = json.dumps(corpo, ensure_ascii=False)
        if isinstance(corpo, str):
            corpo = corpo.encode("utf-8")
        self.send_response(stato)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def file(self, corpo, tipo):
        """Invia un file, anche a pezzi: molti browser lo pretendono per i video."""
        n, m = len(corpo), re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
        a, b = 0, n - 1
        if m and (m[1] or m[2]):
            a = int(m[1]) if m[1] else max(0, n - int(m[2]))
            b = min(n - 1, int(m[2])) if m[1] and m[2] else n - 1
            if a > b:
                m, a, b = None, 0, n - 1
        else:
            m = None
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(b - a + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "private, max-age=86400")
        if m: self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, n))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo[a:b + 1])

    def base(self):
        """Indirizzo pubblico del sito, da mettere nel QR."""
        b = os.environ.get("RENDER_EXTERNAL_URL")
        return b.rstrip("/") if b else "http://" + self.headers.get("Host", "localhost")[:60]

    def attendi(self, g, vista, u):
        """Tiene la richiesta in attesa finche' non cambia qualcosa: aggiornamenti immediati, poco traffico."""
        nota = parse_qs(u.query).get("k", [""])[0]
        limite = time.monotonic() + ATTESA
        with g.lock:
            while True:
                if g.chiusa:
                    return {"senza_partita": True, "chiusa": True}
                s = vista()
                h = hashlib.md5(json.dumps({k: v for k, v in s.items() if k != "resta"}).encode()).hexdigest()[:10]
                manca = limite - time.monotonic()
                if h != nota or manca <= 0:
                    s["k"] = h
                    return s
                g.cambio.wait(manca)

    def do_HEAD(self):
        self.do_GET()

    media=MEDIA
    temi=TEMI
    def do_GET(self):
        u = urlsplit(self.path)
        p = u.path
        if p in ("/volti.png","/volti2.png","/test.mp3","/palco.jpg"):
            with open(os.path.join(QUI,"web",p[1:]),"rb") as f:
                return self.file(f.read(),"audio/mpeg" if p.endswith("mp3") else "image/jpeg" if p.endswith("jpg") else "image/png")
        if p in ("/voce.mp3","/labbra.json"):
            param=parse_qs(u.query)
            g=self.stanze.trova(param.get("c",[""])[0])
            if not g:return self.manda({},stato=404)
            with g.lock:
                s=g.vista_tv()
                if param.get("f",[""])[0]!=s["fase"]:return self.manda({},stato=409)
                if s["fase"]=="tutorial":
                    sid=param.get("si",[str(s["si"])])[0]
                    if not sid.isdigit() or int(sid) not in (g.si,g.si+1) or int(sid)>=len(g.slide):return self.manda({},stato=409)
                    s["slide"]=g.slide[int(sid)]
                i=param.get("i",["0"])[0]
                t=voce.SALUTO if param.get("test")==["1"] else voce.frase(s,int(i) if re.fullmatch(r"[0-9]",i) else 0)
            nome="ugo"
            clip=voce.mp3(t,nome) if t else None
            if clip:return self.manda(clip[1]) if p=="/labbra.json" else self.file(clip[0],"audio/mpeg")
            return self.manda({},stato=503)
        if p == "/salute":
            return self.manda({"ok": True})
        if p.startswith("/m/"):
            corpo, tipo = MEDIA.leggi(p[3:])
            return self.file(corpo, tipo) if corpo else self.manda({"errore": "File inesistente"}, stato=404)
        pagine = {"/organizzatore":"admin.html","/": "telefono.html", "/tv": "tv.html", "/demo": "demo.html", "/fine": "fine.html"}
        if p in pagine:
            with open(os.path.join(QUI, "web", pagine[p]), "rb") as f:
                return self.manda(f.read(), "text/html; charset=utf-8")
        if p in ("/api/tv", "/api/telefono", "/api/indirizzi"):
            codice = parse_qs(u.query).get("c", [""])[0].strip().upper()
            g = self.stanze.trova(codice)
            if not g:
                return self.manda({"senza_partita": True, "chiusa": codice in self.stanze.chiuse})
        if p == "/api/tv":
            return self.manda(self.attendi(g, g.vista_tv, u))
        if p == "/api/telefono":
            tok = self.headers.get("X-Token", "")
            return self.manda(self.attendi(g, lambda: g.vista_telefono(tok), u))
        if p == "/api/indirizzi":
            b = self.base()
            return self.manda({"url": b.split("://", 1)[1], "codice": codice, "qr": qr_svg(b + "/?c=" + codice)})
        self.manda({"errore": "Pagina inesistente"}, stato=404)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
        except ValueError:
            n = -1
        if self.path=="/api/admin" and 0<n<=30000000:return archivio.admin(self,n)
        if self.path != "/api/azione" or not 0 <= n <= 4096:
            self.close_connection = True
            return self.manda({"errore": "Richiesta non valida"}, stato=400)
        try:
            d = json.loads(self.rfile.read(n).decode("utf-8"))
            if not isinstance(d, dict): raise ValueError
            if d.get("a") == "crea":
                return self.manda(self.stanze.crea(d.get("demo") is True))
            if d.get("a") == "tv_chiudi":
                return self.manda(self.stanze.chiudi(d.get("c"), d.get("chiave")))
            g = self.stanze.trova(d.get("c"))
            if not g:
                raise Errore("Questa partita non c'è più")
            with g.lock:
                r = g.azione(self.headers.get("X-Token", ""), d)
                self.stanze.checkpoint(str(d.get("c")).strip().upper(),g)
                g.cambio.notify_all()
            self.manda(r)
        except Errore as e:
            self.manda({"errore": str(e)}, stato=409)
        except (ValueError, TypeError):
            self.manda({"errore": "Richiesta non valida"}, stato=400)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"     # su Windows eviterebbe l'errore "porta occupata"

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


def main():
    try:
        Web.stanze = Stanze(carica_domande())
    except (OSError, ValueError) as e:
        print("Non riesco a leggere le domande:", e, flush=True)
        return 1
    print("Ugo registrato. Clip disponibili",len(voce.banchi),flush=True)
    srv = Server(("0.0.0.0", PORTA), Web)
    threading.Thread(target=Web.stanze.orologio, daemon=True).start()
    print("Quiz Show acceso sulla porta %d - schermo: /tv" % PORTA, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    import sys
    sys.modules.setdefault("quiz_server",sys.modules[__name__])
    sys.exit(main())
