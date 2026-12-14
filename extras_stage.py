import sys, os, json, numpy as np
sys.path.insert(0,'/home/claude/p/aux2note/CODE'); sys.path.insert(0,'/home/claude/arr')
import warnings; warnings.filterwarnings('ignore')
import build208 as X, build as B
from lib_sampler import Bank
TW=B.TW; total=B.total; T='/tmp/tj/samples/'
LIB={'NYLON':([T+'guitar-nylon'],dict(rel=.4),'tonejs-instruments nylon guitar recordings'),
     'ACOUSTIC':([T+'guitar-acoustic'],dict(rel=.4),'tonejs-instruments acoustic guitar recordings'),
     'ELECTRIC':([T+'guitar-electric'],dict(rel=.5),'tonejs-instruments electric guitar recordings'),
     'EBASS':([T+'bass-electric'],dict(rel=.3),'tonejs-instruments electric bass recordings'),
     'HARMONIUM':([T+'harmonium'],dict(rel=.25),'tonejs-instruments harmonium recordings')}
MAP={'NYLON':['Nylon Guitar','Nylon Guitar II','Lute','Ukulele','Charango','Oud'],'ACOUSTIC':['Acoustic Guitar','Mandolin','Bouzouki'],'ELECTRIC':['Electric Guitar Clean'],
     'EBASS':['Electric Bass'],'HARMONIUM':['Harmonium','Accordion']}
lab=json.load(open('real2_labels.json')); done=0
for key,names in MAP.items():
    d,kw,l=LIB[key]; b=Bank(d,**kw); print(key,'files',b.n,'octave offset',b.off,'range',int(b.keys.min()),int(b.keys.max()))
    for n in names:
        w=b.render([(TW(s),TW(s+dd)-TW(s),p,v) for s,dd,p,v,k in X.P[n]],total)
        np.save('stems_real2/'+n.replace(' ','_')+'.npy',w); lab[n]=l+(' (stand-in)' if n in ('Lute','Ukulele','Charango','Oud','Mandolin','Bouzouki','Accordion') else ''); done+=1; print(f'  {n:24s} peak {float(np.abs(w).max()):.2f}')
json.dump(lab,open('real2_labels.json','w'),indent=1); print('extras done',done)
