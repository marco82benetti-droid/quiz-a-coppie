import itertools,math,io,wave,random,array
nomi=dict(canzone='Indovina la canzone',parola='Completa la parola',rebus='Rebus',ordine='In ordine nel tempo',memoria='Memoria visiva',differenze='Trova le differenze',prezzo='Indovina il prezzo')
regole=dict(zip(nomi,['Riconosci la melodia e prenotati.','Ricostruisci la parola misteriosa.','Unisci i nomi delle immagini o le lettere.','Scegli la sequenza dal fatto più antico al più recente.','Ricorda i simboli da sinistra a destra. Spariranno tra poco!','Confronta le due file e individua la posizione diversa.','Stima il totale in euro sul telefono. Vince chi si avvicina di più.']))
def genera(d,m):
 r=random.Random(789)
 for k in nomi:d[k]=[]
 def add(t,q,a,b=None,c='cultura',**kw):
  d[t].append(dict(domanda=q,giusta=a,sbagliate=b or [],livello=1,categoria=c,**kw))
 songs={'Fra Martino':'12311231345345565431565431','Brilla brilla la stellina':'11556654433221','Inno alla gioia':'334554321123322','Jingle Bells':'33333335123','London Bridge':'5654345234345','Oh Susanna':'123553123221'}
 for j,(title,line) in enumerate(songs.items()):
  f='suoni/tune%d.wav'%j
  buf=io.BytesIO()
  with wave.open(buf,'wb') as w:
   w.setparams((1,2,16000,0,'NONE',''))
   for n in line:
    x=2*math.pi*[0,262,294,330,349,392,440][int(n)]/16000
    w.writeframes(array.array('h',(int(17000*min(i/100,1)*(1-i/5400)**2*(math.sin(x*i)+.23*math.sin(2*x*i))) for i in range(5400))).tobytes())
  m.zip[f]=buf.getvalue()
  add('canzone','Che melodia è?',title,r.sample([a for a in songs if a!=title],3),'musica',file=f)
 for word in 'CARNEVALE FOTOGRAFIA CICLISMO ASTRONAUTA CARAMELLA OMBRELLO POMODORO BIBLIOTECA MONTAGNA TRAMONTO STAZIONE GIRASOLE PANETTONE CAMPIONE TELEFONO FARFALLA'.split():
  i=r.randrange(1,len(word)-2);a=word[i:i+2]
  add('parola',word[:i]+' _ _ '+word[i+2:],a,r.sample([s for s in 'AR TO VA CE NE LI SO PP RI LA NA ME'.split() if s!=a],3))
 reb={'☀ − E + DATO':'Soldato','RE + BUS':'Rebus','MA + RE':'Mare','PI + ANO':'Piano','BAR + CA':'Barca','PA + PESCE − PES':'Pace','RE + TE':'Rete','FI + ORE':'Fiore','PORTA + FOGLI':'Portafogli','LUNA − NA + CE':'Luce','CANE − NE + SA':'Casa','PANE − NE + LA':'Pala','SALE − LE + PONE':'Sapone','🍎 + GRANA':'Melagrana','RE + GA + LO':'Regalo','PESCE − CE + CA':'Pesca'}
 for q,a in reb.items():add('rebus',q,a,r.sample([v for v in reb.values() if v!=a],3))
 events=['Piramidi di Giza','Roma imperiale','Dante','Colombo in America','Napoleone','Primo volo dei Wright','Titanic','Sbarco sulla Luna','Euro in contanti']
 choices=[''.join(p) for p in itertools.permutations('ABC')]
 for group in r.sample(list(itertools.combinations(events,3)),24):
  items=list(group);r.shuffle(items)
  key=''.join('ABC'[items.index(x)] for x in group)
  add('ordine','  •  '.join(letter+' · '+v for letter,v in zip('ABC',items)),key,r.sample([x for x in choices if x!=key],3),'storia')
 for i in range(24):
  seq=r.sample(list('★●◆▲♥☂☀♫'),6);j=r.randrange(6)
  add('memoria','Qual era il simbolo in posizione %d?'%(j+1),seq[j],r.sample([x for x in seq if x!=seq[j]],3),sequenza='   '.join(seq))
  j=r.randrange(4);a=seq[:4];b=a[:];b[j]=seq[4]
  add('differenze','  '.join(a)+'\n'+'  '.join(b),str(j+1),[str(k+1) for k in range(4) if j!=k], 'curiosita')
  n,p,s=r.randint(2,8),r.randint(5,35),r.choice([10,20,25,50])
  add('prezzo',f'{n} biglietti da {p} € con il {s}% di sconto. Quanto paghi?',round(n*p*(100-s)/100,2),c='curiosita',unita='euro')
