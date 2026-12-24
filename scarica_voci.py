import voce
if __name__=='__main__':
    if len(voce.banchi)!=1414:
        raise RuntimeError("Audio incompleto. Carica tutti i file ugo_*.dat")
    for z in voce.archivi:
        if z.testzip():raise RuntimeError("File danneggiato "+z.filename)
    for t in (voce.SALUTO,voce.BASE):
        if voce.percorso(t).name not in voce.banchi or not voce.mp3(t)[0]:raise RuntimeError("Audio mancante")
    print("Ugo MP3 OK",len(voce.banchi))
