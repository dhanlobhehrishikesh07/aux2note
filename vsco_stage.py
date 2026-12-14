import sys, os, time, numpy as np
sys.path.insert(0,'/home/claude/p/aux2note/CODE'); sys.path.insert(0,'/home/claude/arr')
import warnings; warnings.filterwarnings('ignore')
import build208 as X, build as B
from vsco_sampler import Bank
TW=B.TW; SR=48000
F={'VLN':'Strings/Violin Section/susVib','VLNP':'Strings/Violin Section/Pizz','VLNT':'Strings/Violin Section/Trem','SOLOVLN':'Strings/Solo Violin/Arco Vib',
 'VLA':'Strings/Viola Section/susvib','VLAS':'Strings/Viola Section/spic','VLAT':'Strings/Viola Section/trem',
 'VC':'Strings/Cello Section/susvib','VCS':'Strings/Cello Section/spic','VCP':'Strings/Cello Section/pizzT','CB':'Strings/Solo Contrabass/SusVib','CBP':'Strings/Solo Contrabass/Pizz',
 'HARP':'Strings/Harp','TPT':'Brass/Trumpet/susvib','TPTM':'Brass/Trumpet/straightM-sus','HN':'Brass/F Horn/sus','TBN':'Brass/Tenor Trombone/sus','TUBA':'Brass/Tuba/sus',
 'FL':'Woodwinds/Flute/susvib','FLN':'Woodwinds/Flute/susNV','PIC':'Woodwinds/Piccolo/Sus','OB':'Woodwinds/Oboe/Sus','CL':'Woodwinds/Clarinet/susLong','BN':'Woodwinds/Bassoon/sus'}
REL={'VLN':.3,'VLNP':.15,'VLNT':.3,'SOLOVLN':.3,'VLA':.3,'VLAS':.1,'VLAT':.3,'VC':.3,'VCS':.1,'VCP':.15,'CB':.3,'CBP':.15,'HARP':2.5,'TPT':.15,'TPTM':.15,'HN':.25,'TBN':.2,'TUBA':.2,'FL':.15,'FLN':.15,'PIC':.12,'OB':.15,'CL':.15,'BN':.15}
MAP={}
def add(key,*names):
    for n in names: MAP[n]=key
add('VLN','Violins I','Violins III','Violins I B (Divisi)','Violins II','Violins II B (Divisi)','Violins Harmonics','Violins Sul Ponticello')
add('SOLOVLN','Solo Violin'); add('VLNP','Pizzicato Violins','Pizzicato Strings'); add('VLNT','Violins Tremolo High','Tremolo Strings')
add('VLA','Violas','Violas II','Violas B','Solo Viola'); add('VLAS','Violas Col Legno'); add('VLAT','Violas Tremolo')
add('VC','Cellos','Cellos II','Cellos B','Solo Cello','Viola da Gamba'); add('VCS','Cellos Col Legno'); add('VCP','Pizzicato Cellos')
add('CB','Double Basses','Basses B (Low Octave)','Solo Double Bass'); add('CBP','Pizzicato Basses')
add('HARP','Harp','Harp II','Harp III (Bass Harp)')
add('TPT','Trumpet','Trumpet II','Trumpet III','Solo Trumpet','Piccolo Trumpet','Cornet','Flugelhorn'); add('TPTM','Muted Trumpet')
add('HN','French Horn','French Horn II','Horn III','Horn IV','Solo Horn','Mellophone','Alto Horn','Wagner Tuba')
add('TBN','Trombone','Trombone II','Trombone III','Bass Trombone','Euphonium'); add('TUBA','Tuba','Tuba II (Contrabass)','Sousaphone')
add('FL','Flute','Flute II'); add('FLN','Alto Flute','Bass Flute'); add('PIC','Piccolo')
add('OB','Oboe','Oboe II','Solo Oboe','English Horn','Bass Oboe','Heckelphone')
add('CL','Clarinet','Clarinet II','Solo Clarinet (Chalumeau)','Bass Clarinet','Eb Clarinet','Alto Clarinet','Basset Horn'); add('BN','Bassoon','Bassoon II','Contrabassoon','Solo Bassoon')
add('FLN','Bansuri','Shakuhachi','Ney'); add('SOLOVLN','Fiddle','Erhu')
import vsco_sampler; vsco_sampler.ROOT='/tmp/vsco2/'
if __name__=='__main__':
    os.makedirs('/home/claude/arr/stems_vsco',exist_ok=True); total=B.total; banks={}; t0=time.time(); done=0
    order=sorted(MAP.items(),key=lambda kv:kv[1])
    for name,key in order:
        path='/home/claude/arr/stems_vsco/'+name.replace('/','_').replace(' ','_')+'.npy'
        if os.path.exists(path): continue
        if key not in banks:
            banks.clear(); banks[key]=Bank(F[key],rel=REL[key])      # one folder in memory at a time
        ev=[(TW(s),TW(s+d)-TW(s),p,v) for s,d,p,v,k in X.P[name]]
        w=banks[key].render(ev,total)
        if float(np.abs(w).max())<=0: print('EMPTY',name); continue
        np.save(path,w); done+=1; print(f'{name:28s} {key:7s} off{banks[key].off:+d} notes {len(ev):4d} peak {float(np.abs(w).max()):.2f}',flush=True)
        if time.time()-t0>240: print('time budget reached; rerun to continue'); break
    print('done',done,'in %.0fs'%(time.time()-t0))
