import numpy as np, mido, math
MID='/mnt/user-data/uploads/janam-janam-dilwale-arijit-singh-janam-janam-dilwale.mid'
TPB=480
def read_notes(tr):
    t=0;on={};o=[]
    for x in tr:
        t+=x.time
        if x.type=='note_on' and x.velocity>0: on.setdefault(x.note,[]).append((t,x.velocity))
        elif x.type in('note_off','note_on') and on.get(x.note):
            s,v=on[x.note].pop(0); o.append((s/TPB,t/TPB,x.note,v))
    return sorted(o)
m=mido.MidiFile(MID)
R=read_notes(m.tracks[0]); L=read_notes(m.tracks[1])
END=max(n[1] for n in R+L)
NAMES=['C','C#','D','Eb','E','F','F#','G','Ab','A','Bb','B']
TEMPL={'':[0,4,7],'m':[0,3,7],'dim':[0,3,6]}
DIA={7,9,10,0,2,3,5,6}
def detect(w,bass_pc):
    best=(-1e9,None)
    for r in range(12):
        for q,iv in TEMPL.items():
            pcs=[(r+i)%12 for i in iv]
            sc=sum(w[p] for p in pcs)-0.6*(w.sum()-sum(w[p] for p in pcs))
            if all(p in DIA for p in pcs): sc+=1.0
            if r==bass_pc: sc+=1.5
            if sc>best[0]: best=(sc,dict(root=r,q=q,pcs=pcs,name=NAMES[r]+q))
    return best[1]
NBLK=int(math.ceil((END-1)/6))+1
BLOCKS=[]
for j in range(NBLK):
    s=6*j+1; e=s+6
    w=np.zeros(12); lows=[]
    for a,b,p,v in L:
        if s<=a<e: w[p%12]+=1.0; lows.append((p,a))
    for a,b,p,v in R:
        if s<=a<e or (j==0 and a<1): w[p%12]+=0.5
    if w.sum()==0: ch=BLOCKS[-1][2] if BLOCKS else dict(root=7,q='m',pcs=[7,10,2],name='Gm')
    else:
        bass=min(lows)[0]%12 if lows else -1
        ch=detect(w,bass)
    BLOCKS.append((0 if j==0 else s,e,ch))
def chord_at(beat):
    j=int(max(0,min(NBLK-1,math.floor((beat-1)/6))))
    return BLOCKS[j][2]
if __name__=='__main__':
    print('end beat',END,'blocks',NBLK)
    print(' '.join(b[2]['name'] for b in BLOCKS))
    print('RH vel',sorted(set(n[3] for n in R))[:10],'LH vel',sorted(set(n[3] for n in L))[:10])
    gaps=[(R[i][1],R[i+1][0]) for i in range(len(R)-1) if R[i+1][0]-R[i][1]>=1.5]
    print('melody gaps>=1.5 beats:',len(gaps),gaps[:8])
