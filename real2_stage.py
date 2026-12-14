import sys, os, re, time, json, numpy as np
sys.path.insert(0,'/home/claude/p/aux2note/CODE'); sys.path.insert(0,'/home/claude/arr')
import warnings; warnings.filterwarnings('ignore')
import build208 as X, build as B
from lib_sampler import Bank, OneShot
TW=B.TW; SR=48000; V='/tmp/vcsl/'; SS='/tmp/sso/Sonatina Symphonic Orchestra/Samples/'
ZI=V+'Chordophones/Zithers/'; ID=V+'Idiophones/Struck Idiophones/'; ME=V+'Membranophones/Struck Membranophones/'; AE=V+'Aerophones/'
PIT={ # key: (dirs, kwargs, label)
 'STEINWAY':([ZI+'Grand Piano, Steinway B/NoSus'],dict(rel=.35),'VCSL Steinway B grand piano'),
 'KNIGHT':([ZI+'Upright Piano, Knight/Sustains'],dict(rel=.3),'VCSL Knight upright piano'),
 'HARPSI':([ZI+'Harpsichord, English/Sustains/Normal'],dict(rel=.12),'VCSL English harpsichord'),
 'ORGAN_Q':([AE+'Edge-blown Aerophones/Pipe Organ/Quiet'],dict(rel=.2),'VCSL pipe organ'),
 'ORGAN_L':([AE+'Edge-blown Aerophones/Pipe Organ/Loud'],dict(rel=.2),'VCSL pipe organ'),
 'TSAX':([AE+'Reed Aerophones/Tenor Saxophone/Vibrato',AE+'Reed Aerophones/Tenor Saxophone/Non-Vibrato'],dict(rel=.15),'VCSL tenor saxophone'),
 'SSAX':([AE+'Reed Aerophones/Saxello/Vibrato',AE+'Reed Aerophones/Saxello/Non-Vibrato'],dict(rel=.15),'VCSL saxello'),
 'RECORDER':([AE+'Edge-blown Aerophones/Baroque Alto Recorder/SusVib',AE+'Edge-blown Aerophones/Baroque Alto Recorder/Sustain'],dict(rel=.1),'VCSL baroque alto recorder'),
 'HARMONICA':([AE+'Free Aerophones/Harmonica-Hohner-Special20-C/Sustains/Normal',AE+'Free Aerophones/Harmonica-Hohner-Special20-C/Sustains/Vib'],dict(rel=.15),'VCSL Hohner harmonica'),
 'KALIMBA':([V+'Idiophones/Plucked Idiophones/Kalimba, Kenya'],dict(rel=1.0),'VCSL Kenyan kalimba'),
 'CHARP':([V+'Chordophones/Composite Chordophones/Concert Harp'],dict(rel=2.5),'VCSL concert harp'),
 'FHARP':([V+'Chordophones/Composite Chordophones/Folk Harp'],dict(rel=2.0),'VCSL folk harp'),
 'MARIMBA':([ID+'Marimba'],dict(rel=.5),'VCSL marimba'),
 'VIBES':([ID+'Vibraphone/Hard Mallets',ID+'Vibraphone/Soft Mallets'],dict(rel=1.5),'VCSL vibraphone'),
 'XYLO':([ID+'Xylophone/Medium Mallets'],dict(rel=.3,off_override=12),'VCSL xylophone'),
 'GLOCK':([ID+'Glockenspiel'],dict(rel=1.0,off_override=12),'VCSL glockenspiel'),
 'CHIMES':([ID+'Tubular Bells 1'],dict(rel=3.0,off_override=12),'VCSL tubular bells'),
 'HCHIMES':([ID+'Hand Chimes'],dict(rel=1.5),'VCSL hand chimes'),
 'GLASS':([V+'Idiophones/Friction Idiophones/Wine Glasses'],dict(rel=.6),'VCSL wine glasses'),
 'CELESTE':([SS+'Celeste'],dict(rel=1.0),'Sonatina celeste'),
 'CROTALES':([SS+'Crotales'],dict(rel=1.5),'Sonatina crotales'),
 'CHFEM':([SS+'Chorus'],dict(rel=.5,pattern='chorus-female',fold=(67,84)),'Sonatina female chorus'),
 'CHMALE':([SS+'Chorus'],dict(rel=.5,pattern='chorus-male',fold=(43,65)),'Sonatina male chorus'),
 'ALTOFL':([SS+'Alto Flute'],dict(rel=.15),'Sonatina alto flute'),'BASSCL':([SS+'Bass Clarinet'],dict(rel=.15),'Sonatina bass clarinet'),
 'BASSTBN':([SS+'Bass Trombone'],dict(rel=.2),'Sonatina bass trombone'),'CORANG':([SS+'Cor Anglais'],dict(rel=.15),'Sonatina cor anglais'),
 'CBSN':([SS+'Contrabassoon'],dict(rel=.15),'Sonatina contrabassoon'),
 'TIMP':([ME+'Timpani 2/Hit'],dict(rel=1.5,note_from_f0='timp'),'VCSL timpani')}
PMAP={}
def addp(key,*names):
    for n in names: PMAP[n]=key
addp('STEINWAY','Piano','Piano III (High Octave)'); addp('KNIGHT','Piano II (Low Octave)','Honky-Tonk Piano'); addp('HARPSI','Harpsichord')
addp('ORGAN_Q','Pipe Organ','Reed Organ'); addp('TSAX','Tenor Saxophone','Baritone Saxophone'); addp('SSAX','Soprano Saxophone','Alto Saxophone')
addp('RECORDER','Recorder','Tin Whistle'); addp('HARMONICA','Harmonica'); addp('KALIMBA','Kalimba'); addp('CHARP','Harp II','Harp III (Bass Harp)'); addp('FHARP')
addp('MARIMBA','Marimba','Marimba II (Low)'); addp('VIBES','Vibraphone'); addp('XYLO','Xylophone'); addp('GLOCK','Glockenspiel'); addp('CHIMES','Tubular Bells')
addp('HCHIMES','Handbells'); addp('GLASS','Glass Harmonica','Singing Bowl'); addp('CELESTE','Celesta','Toy Piano'); addp('CROTALES','Crotales')
addp('CHFEM','Sopranos (Aah)','Altos (Aah)','Female Choir (Ooh)','Boys Choir','Boy Soprano Solo',"Children's Choir",'Solo Soprano','Solo Mezzo-Soprano','Solo Alto','Vocalise Choir','Humming Voices','Choir (Aah)')
addp('CHMALE','Tenors (Aah)','Basses (Aah)','Male Choir (Ooh)','Solo Tenor','Solo Baritone','Solo Bass Voice','Monks (Chant Drone)')
addp('ALTOFL','Alto Flute'); addp('BASSCL','Bass Clarinet'); addp('BASSTBN','Bass Trombone'); addp('CORANG','English Horn','Bass Oboe','Heckelphone','Duduk')
addp('CBSN','Contrabassoon'); addp('TIMP','Timpani','Timpani II')
# one-shot (unpitched) set-ups: name -> (dirs, include, exclude, label, {kind: tokens})
SSP=SS+'Percussion'
OS={
 'Snare Drum':([SSP],['snare-lh','snare-rh'],None,'Sonatina concert snare',None),
 'Bass Drum':([SSP],['bass_drum'],None,'Sonatina bass drum',None),
 'Floor Tom':([ME+'Tom 1/Stick'],None,None,'VCSL floor tom',None),
 'Piatti (Crash Cymbals)':([SSP],['piatti'],None,'Sonatina piatti',None),
 'Tam-Tam':([SSP],['tamtam'],None,'Sonatina tam-tam',None),
 'Gong':([ID+'Gong 1'],['gong_f','gong_mf','gong_p','gong_fff','gong_2'],None,'VCSL gong',None),
 'Triangle':([SSP],['triangle-opn','triangle-mtd'],None,'Sonatina triangle',None),
 'Tambourine':([ID+'Tambourine 1'],['hit'],None,'VCSL tambourine',None),
 'Hi-Hat':([ID+'Hi-Hat Cymbal'],None,['loose'],'VCSL hi-hat',{'c':['hitc','close'],'o':['hito']}),
 'Cabasa':([SSP],['cabasa'],None,'Sonatina cabasa',None),'Guiro':([ID+'Guiro'],['hit','fast','med'],None,'VCSL guiro',None),
 'Claves':([ID+'Claves'],['hit'],None,'VCSL claves',None),'Wood Block':([ID+'Woodblock'],None,None,'VCSL wood block',None),
 'Shaker':([ID+'Shaker, Small'],['down','up'],None,'VCSL shaker',None),'Sleigh Bells':([SSP],['sleigh_bells'],None,'Sonatina sleigh bells',None),
 'Manjira':([SSP,ID+'Finger Cymbals'],['finger_cymbal','fing_cymb'],None,'Sonatina/VCSL finger cymbals',None),
 'Castanets':([SSP],['castanets'],None,'Sonatina castanets',None),
 'Congas':([SSP],['conga'],None,'Sonatina congas',{'open':['opn'],'slap':['slp'],'tap':['mut']}),
 'Bongos':([ME+'Bongos'],['hit'],None,'VCSL bongos',None),'Cajon':([ID+'Cajon'],['hit'],None,'VCSL cajon',None),
 'Djembe':([ME+'Darbuka'],['hit'],None,'VCSL darbuka (hand drum stand-in)',None),
 'Dholak':([ME+'Frame Drum'],['hit','hand'],None,'VCSL frame drum (hand-drum stand-in)',None),
}
def vel_(v): return float(v)
def events_oneshot(name):
    return [(TW(s),TW(s+d)-TW(s),float(v),k) for s,d,k,v,_ in X.P[name]]
def render_name(name,total,banks):
    ev=X.P[name]
    if name in PMAP:
        key=PMAP[name]
        if key=='FHARP': pass
        if key not in banks:
            banks.clear(); d,kw,lab=PIT[key]; banks[key]=Bank(d,**kw)
        return banks[key].render([(TW(s),TW(s+d)-TW(s),p,v) for s,d,p,v,k in ev],total),PIT[key][2]
    if name=='Harp II' or name=='Harp III (Bass Harp)': pass
    if name in OS:
        dirs,inc,exc,lab,kmap=OS[name]; key=('OS',name)
        if key not in banks: banks.clear(); banks[key]={}
        pools=banks[key]; buf=np.zeros(total,np.float32)
        evs=events_oneshot(name); groups={}
        for s,d,v,k in evs: groups.setdefault(k if kmap else None,[]).append((s,d,v))
        for k,E in groups.items():
            if k not in pools:
                tok=kmap.get(k) if kmap else None
                inc2=tok if tok else inc
                o=OneShot(dirs,include=inc2,exclude=exc)
                if o.n==0: o=OneShot(dirs,include=inc,exclude=exc)
                pools[k]=o
            buf+=pools[k].render([(s,d,v) for s,d,v in E],total)
        return buf,lab
    if name=='Suspended Cymbal':
        a=OneShot([ID+'Clash Cymbals 1'],include=None); b=OneShot([SSP],include=['cymbal_roll'])
        ca=[(TW(s),0,float(v)) for s,d,k,v,_ in ev if k=='crash']; cb=[(TW(s),TW(s+d)-TW(s),float(v)) for s,d,k,v,_ in ev if k=='swell']
        return a.render(ca,total)+b.render(cb,total,fade=.6),'VCSL crash cymbals + Sonatina cymbal roll'
    if name=='Ocean Drum':
        o=OneShot([V+'Membranophones/Other Membranophones/Ocean Drum']); E=[(TW(s),k[1]*B.SPB,float(v)) for s,d,k,v,_ in ev]
        return o.render(E,total,fade=1.0),'VCSL ocean drum'
    if name in ('Mark Tree','Wind Chimes'):
        o=OneShot([V+'Idiophones/Struck Idiophones/Mark Trees',SSP],include=['windchimes_desc','bell_tree'] if name=='Mark Tree' else ['windchimes_desc','windchimes_fast','bar_chimes'])
        starts=[]; last=-9
        for s,d,p,v,k in sorted(ev,key=lambda e:e[0]):
            if s-last>1.0: starts.append((TW(s),0,float(v)))
            last=s
        return o.render(starts,total),('VCSL/Sonatina mark tree' if name=='Mark Tree' else 'VCSL/Sonatina wind chimes')
    return None,None
if __name__=='__main__':
    os.makedirs('/home/claude/arr/stems_real2',exist_ok=True); total=B.total; banks={}; t0=time.time(); lab={}
    if os.path.exists('/home/claude/arr/real2_labels.json'): lab=json.load(open('/home/claude/arr/real2_labels.json'))
    for name,*_ in sorted([(n,) for n,*_ in X.ALL],key=lambda t:str(PMAP.get(t[0],OS.get(t[0],[0,0])[0]))):
        path='/home/claude/arr/stems_real2/'+name.replace('/','_').replace(' ','_')+'.npy'
        if os.path.exists(path): continue
        try: w,label=render_name(name,total,banks)
        except Exception as e: print('ERROR',name,repr(e)[:120]); continue
        if w is None: continue
        if float(np.abs(w).max())<=1e-6: print('EMPTY',name); continue
        np.save(path,w); lab[name]=label; print(f'{name:28s} {label:44s} peak {float(np.abs(w).max()):.2f}',flush=True)
        json.dump(lab,open('/home/claude/arr/real2_labels.json','w'),indent=1)
        if time.time()-t0>235: print('time budget reached; rerun'); break
    print('done; stems',len(os.listdir('/home/claude/arr/stems_real2')),'%.0fs'%(time.time()-t0))
