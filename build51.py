import sys, numpy as np, time, os
sys.path.insert(0,'/home/claude/arr'); sys.path.insert(0,'/home/claude/p/aux2note/CODE')
import build as B
import synth as S
from synth import SR,mtof
from analysis import END,BLOCKS,chord_at
from build import (P,INS,MEL,melody_part,block_part,bar_part,pitch_in,pitches,harm_below,harm_above,step_up,sec,gaps)
def rng_(*spans):
    return B.smooth(lambda b: next((l for lo,hi,l in spans if lo<=b<hi),0))
ST=END+3
ev=lambda *a:a
# ---------- new parts ----------
P['Piccolo']=melody_part(24,rng_((240,ST,.5)))
P['English Horn']=melody_part(0,rng_((48,96,.55)),'below')
def bcl(s,e,ch,l): return [(s,e-s+.1,pitch_in(ch['root'],38,49),.7*l,{})]
P['Bass Clarinet']=block_part(rng_((96,ST,.6)),bcl)
def cbn(s,b,ch,l): return [(s,2.6,pitch_in(ch['root'],26,37),.8*l,{})]
P['Contrabassoon']=bar_part(rng_((192,ST,.6)),cbn)
P['Alto Flute']=melody_part(0,rng_((48,96,.5),(192,240,.5)),'above')
P['Alto Saxophone']=melody_part(0,rng_((96,144,.6)),'below',slide=.6)
P['Trumpet II']=melody_part(0,rng_((240,ST,.7)),'below')
def hn2(s,b,ch,l):
    q=sorted(pitches(ch['pcs'],50,62))[:2]; return [(s+k,.5,x,.6*l,{}) for k in (1,2) for x in q]
P['French Horn II']=bar_part(rng_((192,ST,.55)),hn2)
def tuba(s,b,ch,l): return [(s,2.5,pitch_in(ch['root'],27,38),.85*l,{})]
P['Tuba']=bar_part(rng_((192,ST,.55)),tuba)+[(END-3,6,43-12,.7,{})]
def btb(s,e,ch,l): return [(s,e-s+.1,pitch_in(ch['root'],34,45),.7*l,{})]
P['Bass Trombone']=block_part(rng_((240,ST,.85)),btb)
P['Solo Violin']=melody_part(0,rng_((144,192,.8)),slide=.8)
P['Violins III']=[(s,d,p+12,v,k) for s,d,p,v,k in melody_part(0,rng_((192,240,.4),(240,ST,.6)),'above')]
def pizz(s,b,ch,l):
    tri=sorted(pitches(ch['pcs'],55,70))[:3]; return [(s+k,.3,x,.55*l,{}) for k in (1,2) for x in tri[:2]]
P['Pizzicato Strings']=bar_part(rng_((96,ST,.6)),pizz)
P['Solo Cello']=melody_part(-12,rng_((48,96,.75)),slide=.5)
def pzb(s,b,ch,l):
    return [(s,.4,pitch_in(ch['root'],31,42),.9*l,{}),(s+2,.4,pitch_in(ch['pcs'][2],36,47),.6*l,{})]
P['Pizzicato Basses']=bar_part(rng_((96,192,.7)),pzb)
def mar(s,b,ch,l):
    ps=pitches(ch['pcs'],60,84); pat=[0,2,1,2,1,2]; return [(s+k*.5,.5,ps[pat[k]],.6*l,{}) for k in range(6)]
P['Marimba']=bar_part(rng_((96,192,.5)),mar)
def vib(s,e,ch,l): return [(s,5.5,q,.5*l,{}) for q in [pitch_in(ch['pcs'][1],60,71),pitch_in(ch['pcs'][2],64,76)]]
P['Vibraphone']=block_part(rng_((48,96,.45),(96,144,.4)),vib)
def glock(s,b,ch,l):
    if b%2: return []
    q=pitch_in(ch['pcs'][2],86,98); return [(s,3,q,.7*l,{}),(s+1,3,q+(0 if q+7>100 else 7)-(0),.4*l,{})] if False else [(s,3,q,.7*l,{})]
P['Glockenspiel']=bar_part(rng_((192,ST,.45)),glock)
bells=[]
for s,e,ch in BLOCKS:
    if s>=240 and (s//6)%2==0: bells.append((s,20,pitch_in(ch['root'],67,78),.6,{}))
bells+=[(192,20,67,.6,{}),(240,20,67,.7,{})]
P['Tubular Bells']=bells
P['Triangle']=[(b*3+2,0,'hit',v,{}) for b in range(int(END//3)+1) for v in [rng_((192,240,.4),(240,ST,.55))(b*3+2)] if v>0]
P['Tambourine']=[(b*3+k,0,'hit',v*(1 if k==1 else .7),{}) for b in range(int(END//3)+1) for k in (1,2) for v in [rng_((192,240,.4),(240,ST,.55))(b*3)] if v>0]
P['Suspended Cymbal']=[(96-6,6,'swell',.35,{}),(192-6,6,'swell',.5,{}),(240-6,6,'swell',.6,{}),(END-.5,0,'crash',.7,{})]
P['Bass Drum']=[(b*3,0,'hit',v*.8,{}) for b in range(int(END//3)+1) for v in [rng_((192,240,.5 ),(240,ST,.8))(b*3)] if v>0 and (b%2==0 or b*3>=240)]
def dhol(s,b,ch,l):
    ev=[(s,0,'ge',1.0*l,{}),(s+1.5,0,'ta',.6*l,{}),(s+2,0,'ge',.7*l,{}),(s+2.5,0,'ta',.5*l,{})]
    if b%4==3: ev+=[(s+1,0,'ta',.5*l,{}),(s+2.25,0,'ta',.5*l,{}),(s+2.75,0,'ge',.6*l,{})]
    return ev
P['Dholak']=bar_part(rng_((144,ST,.7)),dhol)
P['Manjira']=[(b*3+k,0,'hit',v*(1 if k==0 else .6),{}) for b in range(int(END//3)+1) for k in (0,1,2) for v in [rng_((96,192,.4),(192,240,.5),(240,ST,.6))(b*3)] if v>0]
tan=[]
cyc=0
t0=0.
while t0<END:
    l=rng_((0,96,.5),(96,192,.45),(192,240,.4),(240,ST,.35))(t0)
    for off,p in [(0,50),(1.5,55),(3,55),(4.5,43)]:
        tan.append((t0+off,5,p,.7*l,{}))
    t0+=6
P['Tanpura']=tan
P['Shehnai']=melody_part(0,rng_((192,240,.7)),slide=.7)
san=[]
for s,d,p,v in MEL:
    l=rng_((96,144,.6))(s)
    if l<=0: continue
    for k in range(int(round(d*2))): san.append((s+k*.5,.8,p+12,v*l*(1 if k==0 else .6),{}))
P['Santoor']=san
P['Sarangi']=melody_part(0,rng_((144,192,.65)),'below',slide=1.2)
def harmo(s,e,ch,l): return [(s,e-s+.1,q,.5*l,{}) for q in [pitch_in(ch['root'],48,59),pitch_in(ch['pcs'][1],55,66),pitch_in(ch['pcs'][2],58,69)]]
P['Harmonium']=block_part(rng_((0,96,.45),(192,240,.4)),harmo)

H_V=[1,.8,.6,.5,.4,.3,.22,.15,.1,.06]
NEW=[
('Piccolo',lambda f,d,v,k:S.sustained(f,d,v,[1,.25,.1,.03],atk=.04,rel=.1,vib=(5.5,.003,.2),noise=.03),.8,-.45,.25),
('English Horn',lambda f,d,v,k:S.sustained(f,d,v,[1,.8,.7,.5,.35,.2,.12,.07],atk=.06,rel=.15,vib=(5,.005,.2)),.9,.15,.28),
('Bass Clarinet',lambda f,d,v,k:S.sustained(f,d,v,[1,0,.6,0,.35,0,.2,0,.12],atk=.06,rel=.15,vib=(4.5,.002,.3)),.9,.3,.25),
('Contrabassoon',lambda f,d,v,k:S.sustained(f,d,v,[1,.9,.7,.5,.3,.2,.1],atk=.08,rel=.15,vib=(4.2,.002,.4)),.9,.55,.22),
('Alto Flute',lambda f,d,v,k:S.sustained(f,d,v,[1,.5,.2,.08],atk=.09,rel=.2,vib=(4.8,.005,.3),noise=.06),.9,-.3,.3),
('Alto Saxophone',lambda f,d,v,k:S.sustained(f,d,v,[1,.7,.5,.45,.3,.25,.15,.1],atk=.05,rel=.15,vib=(5,.006,.35),slide=k.get('slide',0)),.9,.15,.25),
('Trumpet II',lambda f,d,v,k:S.sustained(f,d,v,[1,.9,.8,.7,.6,.5,.4,.3,.2,.12],atk=.06,rel=.12,vib=(5,.003,.4),swell=(.3,.2)),.75,.1,.3),
('French Horn II',lambda f,d,v,k:S.sustained(f,d,v,[1,.6,.4,.3,.2,.1,.05],atk=.03,rel=.1,vib=(4.5,.001,.4),swell=(.5,.1)),.85,.55,.25),
('Tuba',lambda f,d,v,k:S.sustained(f,d,v,[1,.8,.5,.3,.15,.08],atk=.08,rel=.2,vib=(4.2,.001,.5)),.9,.6,.22),
('Bass Trombone',lambda f,d,v,k:S.sustained(f,d,v,[1,.9,.7,.5,.35,.2,.1],atk=.12,rel=.25,vib=(4.5,.002,.5),swell=(.4,.5)),.85,.45,.25),
('Solo Violin',lambda f,d,v,k:S.sustained(f,d,v,H_V,atk=.09,rel=.2,vib=(5.7,.007,.2),swell=(.5,.4),noise=.015,slide=k.get('slide',0)),.95,-.15,.3),
('Violins III',lambda f,d,v,k:S.sustained(f,d,v,H_V[:7],atk=.08,rel=.2,vib=(5.5,.004,.3),swell=(.5,.4)),.8,-.65,.3),
('Pizzicato Strings',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.4,.2,.1],7,1,rel=.1,click=.03),.8,-.2,.2),
('Solo Cello',lambda f,d,v,k:S.sustained(f,d,v,[1,.8,.6,.45,.3,.2,.12,.07],atk=.1,rel=.25,vib=(5.2,.006,.25),swell=(.45,.5),slide=k.get('slide',0)),.95,.3,.28),
('Pizzicato Basses',lambda f,d,v,k:S.plucked(f,d,v,[1,.6,.3],5,1,rel=.1,click=.02),.9,.4,.2),
('Marimba',lambda f,d,v,k:S.plucked(f,d,v,[1,.4,.1],4,1.5,ratios=[1,3.93,9.2],rel=.1,click=.03),.8,.25,.2),
('Vibraphone',lambda f,d,v,k:S.vibes(f,d,v),.75,-.1,.3),
('Glockenspiel',lambda f,d,v,k:S.plucked(f,d,v,[1,.5,.3,.15],1.6,.4,ratios=[1,2.76,5.4,8.9],rel=.4,click=.02),.5,.3,.3),
('Tubular Bells',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.5,.3,.2],.5,.25,ratios=[1,2.0,3.0,4.2,5.4],rel=1.0),.45,.0,.4),
('Triangle',None,.3,.35,.2),('Tambourine',None,.35,-.35,.2),('Suspended Cymbal',None,.45,.0,.3),
('Bass Drum',None,.8,.0,.2),('Dholak',None,.7,.12,.15),('Manjira',None,.22,-.5,.2),
('Tanpura',lambda f,d,v,k:S.plucked(f,d,v,[1,.9,.8,.7,.6,.5,.4,.35,.3],.5,.08,rel=.6,buzz=2.5,click=.02),.5,-.05,.35),
('Shehnai',lambda f,d,v,k:S.sustained(f,d,v,[1,1,.9,.8,.7,.6,.5,.4,.3,.2,.15,.1],atk=.04,rel=.12,vib=(6,.005,.2),noise=.02,slide=k.get('slide',0)),.85,.2,.3),
('Santoor',lambda f,d,v,k:S.plucked(f,d,v,[1,.6,.4,.3,.2,.15],2.5,.5,rel=.15,click=.04),.8,-.3,.3),
('Sarangi',lambda f,d,v,k:S.sustained(f,d,v,[1,.9,.8,.6,.5,.4,.3,.2,.12,.08],atk=.1,rel=.2,vib=(5.5,.008,.15),noise=.04,slide=k.get('slide',0)),.85,-.05,.3),
('Harmonium',lambda f,d,v,k:S.sustained(f,d,v,[1,.8,.7,.55,.45,.35,.25,.18,.12,.08],atk=.08,rel=.15,vib=(5,0,0),swell=(.9,.1)),.6,.05,.25),
]
assert len(NEW)==30
INS_ALL=INS+NEW
PERC={'Triangle':lambda v,k:S.triangle_(v),'Tambourine':lambda v,k:S.tambourine(v),'Manjira':lambda v,k:S.manjira(v),
 'Bass Drum':lambda v,k:S.bassdrum(v),'Dholak':lambda v,k:S.dholak(v,k)}
total=B.total
def render(name,fn):
    if name in PERC:
        buf=np.zeros(total,np.float32)
        for s,_,kind,v,_k in P[name]:
            w=PERC[name](float(v),kind); a=int(B.TW(s)*SR); w=w[:total-a]; buf[a:a+len(w)]+=w
        return buf
    if name=='Suspended Cymbal':
        buf=np.zeros(total,np.float32)
        for s,d,kind,v,_k in P[name]:
            w=S.cymbal(B.TW(s+d)-B.TW(s),v,swell=(kind=='swell')) if kind=='swell' else S.cymbal(1,v,swell=False)
            a=int(B.TW(s)*SR); w=w[:total-a]; buf[a:a+len(w)]+=w
        return buf
    return B.render(name,fn)
if __name__=='__main__':
    import soundfile as _sf, project_io
    from tests.fake_stream import make_engine
    from track import Track
    OUT=sys.argv[1]
    _o=_sf.write; project_io.sf.write=lambda f,a,sr,format=None,subtype=None,**k:_o(f,a,sr,format=format,subtype='PCM_16')
    e=make_engine(SR,64); bufs={}
    for name,fn,gain,pan,rv in INS_ALL:
        t0=time.time(); b=render(name,fn); bufs[name]=b
        print(f'{name:18s} n={len(P[name]):4d} peak={np.abs(b).max():.2f} {time.time()-t0:.1f}s',flush=True)
    for name,fn,gain,pan,rv in INS_ALL:
        b=bufs[name]; b=b*(.6/max(np.abs(b).max(),1e-6)); nz=np.nonzero(b)[0]; a0,a1=int(nz[0]),int(nz[-1])+1
        tk=Track(name,SR); tk.load_from_array(b[a0:a1].copy(),a0); tk.gain=gain; tk.pan=pan
        tk.effects.reverb.enabled=True; tk.effects.reverb.room_size=.75; tk.effects.reverb.damping=.4; tk.effects.reverb.mix=rv
        e.add_track(tk)
    e.master_gain=0.1
    project_io.save_project(OUT,e)
    tracks,tr=project_io.load_project(OUT,SR)
    st=project_io.render_mix(tracks,SR,master_gain=.1,master_fx=None,extra_tail_sec=2.5)
    pk=float(np.abs(st).max()); print('probe peak at 0.1:',pk)
    mg=round(0.1*.86/pk,3); e.master_gain=mg
    project_io.save_project(OUT,e)
    print('master_gain',mg,'size MB',os.path.getsize(OUT)/1e6)
