import sys, numpy as np, time, os
sys.path.insert(0,'/home/claude/arr'); sys.path.insert(0,'/home/claude/p/aux2note/CODE')
import build51 as B5
import build as B
import synth as S
from synth import SR
from analysis import END,BLOCKS,chord_at
from build import P,MEL,melody_part,block_part,bar_part,pitch_in,pitches,harm_below,harm_above,step_up
rg=B5.rng_
ST=END+3
NB=int(END//3)+1
def repluck(shift,levels,per=.5,decay=.6,slide=0.):
    ev=[]
    for s,d,p,v in MEL:
        l=levels(s)
        if l<=0: continue
        for k in range(max(1,int(round(d/per)))):
            ev.append((s+k*per,per*1.6,p+shift,v*l*(1 if k==0 else decay),{'slide':slide} if (slide and k==0) else {}))
    return ev
def hits(levels,fn):
    ev=[]
    for b in range(NB):
        s=b*3; l=levels(s)
        if l>0: ev+=fn(s,b,chord_at(s),l)
    return ev
def blk(levels,fn): return block_part(levels,fn)
def arp(levels,lo,hi,pat,per=.5,dur=1.6,vel=.6):
    def f(s,b,ch,l):
        ps=pitches(ch['pcs'],lo,hi); n=int(3/per)
        return [(s+k*per,dur,ps[pat[k%len(pat)]%len(ps)],vel*l,{}) for k in range(n)]
    return hits(levels,f)
def pad(levels,lo,hi,idx=(0,1,2),vel=.55,extra=.2):
    def f(s,e,ch,l):
        out=[]
        for i in idx:
            pc=ch['pcs'][i%3]; out.append((s,e-s+extra,pitch_in(pc,lo+3*i,hi-6+3*i if hi-6+3*i>lo+3*i else hi),vel*l,{}))
        return out
    return blk(levels,f)
# ---------------- parts ----------------
# woodwinds
P['Soprano Saxophone']=melody_part(0,rg((144,192,.5)),'above',slide=.5)
P['Tenor Saxophone']=melody_part(-12,rg((96,144,.6)),slide=.5)
P['Baritone Saxophone']=blk(rg((144,240,.55)),lambda s,e,ch,l:[(s,e-s+.1,pitch_in(ch['root'],36,47),.8*l,{})])
P['Bass Flute']=melody_part(-12,rg((0,48,.5)))
P['Recorder']=melody_part(12,rg((96,144,.4)),ornament=True)
P['Pan Flute']=melody_part(0,rg((48,96,.5)))
P['Tin Whistle']=melody_part(12,rg((240,ST,.4)),ornament=True)
P['Harmonica']=blk(rg((192,240,.45)),lambda s,e,ch,l:[(s,e-s+.1,pitch_in(ch['pcs'][1],60,71),.6*l,{}),(s,e-s+.1,pitch_in(ch['pcs'][2],64,75),.5*l,{})])
P['Duduk']=melody_part(0,rg((0,48,.55)),slide=.8)
# brass
P['Flugelhorn']=melody_part(0,rg((192,240,.6)),'below')
P['Euphonium']=blk(rg((240,ST,.6)),lambda s,e,ch,l:[(s,e-s+.1,pitch_in(ch['root'],41,52),.7*l,{}),(s,e-s+.1,pitch_in(ch['pcs'][2],46,57),.55*l,{})])
P['Cornet']=melody_part(0,rg((192,240,.5)))
P['Muted Trumpet']=hits(rg((96,192,.5)),lambda s,b,ch,l:[(s+2,.5,pitch_in(ch['pcs'][1+b%2],62,74),.7*l,{})])
P['Trombone II']=blk(rg((240,ST,.7)),lambda s,e,ch,l:[(s,e-s+.1,pitch_in(ch['pcs'][1],45,56),.65*l,{})])
# strings
P['Violas II']=melody_part(0,rg((192,ST,.6)),'below')
P['Cellos II']=blk(rg((96,192,.55)),lambda s,e,ch,l:[(s,e-s+.1,pitch_in(ch['pcs'][2],45,56),.65*l,{}),(s,e-s+.1,pitch_in(ch['root'],41,52),.7*l,{})])
P['Tremolo Strings']=pad(rg((144,192,.5),(240,ST,.55)),58,76,vel=.5)
P['Erhu']=melody_part(12,rg((48,96,.45)),slide=1.2)
P['Fiddle']=melody_part(0,rg((240,ST,.5)),slide=.6)
# plucked / fretted
P['Mandolin']=repluck(0,rg((144,192,.5)),per=.5,decay=.5)
def ukulele(s,b,ch,l):
    tri=sorted(pitches(ch['pcs'],60,72))[:3]; return [(s+k+i*.03,.4,q,.5*l,{}) for k in (1,2) for i,q in enumerate(tri)]
P['Ukulele']=hits(rg((96,144,.5)),ukulele)
P['Nylon Guitar']=arp(rg((144,192,.55)),48,67,[0,1,2,1,2,1],.5,1.4,.6)
P['Electric Guitar Clean']=hits(rg((240,ST,.5)),lambda s,b,ch,l:[(s,2.8,q,.55*l,{}) for q in sorted(pitches(ch['pcs'],55,70))[:2]] if b%2==0 else [])
P['Electric Bass']=hits(rg((192,ST,.6)),lambda s,b,ch,l:[(s,1.4,pitch_in(ch['root'],28,39),.9*l,{}),(s+1.5,.9,pitch_in(ch['pcs'][2],33,44),.6*l,{})])
P['Oud']=repluck(0,rg((96,144,.5)),per=1.0,decay=.5,slide=.4)
P['Sarod']=repluck(0,rg((192,240,.5)),per=1.0,decay=.5,slide=.5)
P['Veena']=repluck(0,rg((48,96,.5)),per=1.0,decay=.55,slide=.8)
P['Koto']=arp(rg((0,96,.4)),55,79,[0,1,2],1.0,2.0,.6)
P['Harp II']=hits(rg((240,ST,.5)),lambda s,b,ch,l:[(s+k*.25,2.0,q,.55*l,{}) for k,q in enumerate(pitches(ch['pcs'],60,84)[:6])] if b%2==0 else [])
# keys
P['Electric Piano']=hits(rg((96,192,.5)),lambda s,b,ch,l:[(s+k+i*.02,1.2,q,.5*l,{}) for k in (1,2) for i,q in enumerate(sorted(pitches(ch['pcs'],52,67))[:3])])
P['Pipe Organ']=pad(rg((192,ST,.45)),48,72,vel=.5)
P['Accordion']=hits(rg((48,96,.5)),lambda s,b,ch,l:[(s,.8,pitch_in(ch['root'],41,52),.8*l,{})]+[(s+k,.8,q,.55*l,{}) for k in (1,2) for q in sorted(pitches(ch['pcs'],55,67))[:3]])
P['Harpsichord']=arp(rg((96,144,.5)),58,84,[0,1,2,3,2,1],.5,.5,.6)
P['Music Box']=[(s,.6,p+12,v*l,{}) for s,d,p,v in MEL for l in [rg((0,48,.35))(s)] if l>0]
P['Synth Pad']=pad(rg((0,96,.35),(192,ST,.35)),50,72,vel=.5)
P['Synth Arpeggio']=arp(rg((240,ST,.35)),60,84,[0,1,2,3,2,1,0,2,1,3,2,1],.25,.4,.55)
# voices
P['Male Choir (Ooh)']=pad(rg((192,ST,.6)),43,62,idx=(0,2,1),vel=.55)
P['Female Choir (Ooh)']=pad(rg((144,ST,.5)),62,79,vel=.5)
P['Solo Soprano']=melody_part(12,rg((192,240,.6)),slide=.3)
P['Solo Tenor']=melody_part(-12,rg((96,144,.6)))
P['Humming Voices']=pad(rg((0,48,.4)),52,70,vel=.5)
# tuned percussion
P['Xylophone']=[(s,.3,p+12,v*l,{}) for s,d,p,v in MEL for l in [rg((144,192,.4))(s)] if l>0]
P['Kalimba']=arp(rg((96,144,.4)),60,84,[0,2,1,2,0,1],.5,.8,.6)
P['Steel Drum']=melody_part(0,rg((192,240,.45)))
P['Handbells']=blk(rg((48,96,.4)),lambda s,e,ch,l:[(s,3,pitch_in(ch['pcs'][2],72,84),.6*l,{})])
# percussion (kind based)
def pat(levels,items,fill=None):
    def f(s,b,ch,l):
        ev=[(s+o,0,k,v*l,{}) for o,k,v in items]
        if fill and b%4==3: ev+=[(s+o,0,k,v*l,{}) for o,k,v in fill]
        return ev
    return hits(levels,f)
P['Brush Snare']=pat(rg((144,192,.45)),[(1,'x',.7),(2,'x',.6),(2.5,'x',.4)])
P['Hi-Hat']=pat(rg((192,ST,.4)),[(0,'c',.8),(1,'c',.6),(1.5,'c',.4),(2,'c',.6),(2.5,'o',.4)])
P['Cajon']=pat(rg((96,192,.5)),[(0,'low',1.0),(1.5,'slap',.5),(2,'slap',.7)])
P['Congas']=pat(rg((144,ST,.5)),[(0,'open',.9),(1,'slap',.5),(1.5,'tap',.5),(2,'open',.7)],[(2.25,'tap',.5),(2.75,'slap',.6)])
P['Bongos']=pat(rg((192,ST,.4)),[(1,'tap',.5),(2,'tap',.6),(2.5,'tap',.4)],[(1.5,'tap',.5),(2.25,'tap',.5),(2.75,'tap',.6)])
P['Djembe']=pat(rg((240,ST,.55)),[(0,'bass',1.0),(1,'slap',.5),(2,'slap',.6),(2.5,'bass',.5)])
P['Shaker']=pat(rg((96,ST,.35)),[(k*.5,'s',1.0 if k%2==0 else .6) for k in range(6)])
P['Wood Block']=pat(rg((48,96,.4)),[(1,'b',.8),(2,'b',.6)])
P['Gong']=[(96,0,'g',.6,{}),(192,0,'g',.7,{}),(240,0,'g',.8,{}),(END-.5,0,'g',.9,{})]
P['Mridangam']=pat(rg((192,ST,.6)),[(0,'thom',1.0),(1,'ta',.6),(2,'nam',.6),(2.5,'ta',.5)],[(1.5,'ta',.5),(2.25,'nam',.5),(2.75,'ta',.6)])
P['Ghatam']=pat(rg((144,ST,.45)),[(.5,'x',.7),(1.5,'x',.5),(2.5,'x',.7)])
P['Ride Cymbal']=pat(rg((240,ST,.4)),[(0,'x',1.0),(1,'x',.6),(2,'x',.7)])
PC=lambda fn:(lambda v,k:fn(v,k))
PERC=dict(B5.PERC)
PERC.update({'Brush Snare':lambda v,k:S.brush(v),'Hi-Hat':lambda v,k:S.hihat(v,k=='o'),'Cajon':lambda v,k:S.cajon(v,k),
 'Congas':lambda v,k:S.conga(v,k),'Bongos':lambda v,k:S.conga(v,k,f0=420),'Djembe':lambda v,k:S.djembe(v,k),'Shaker':lambda v,k:S.shaker(v),
 'Wood Block':lambda v,k:S.woodblock(v),'Gong':lambda v,k:S.gong(v),'Mridangam':lambda v,k:S.mridangam(v,k),'Ghatam':lambda v,k:S.ghatam(v),
 'Ride Cymbal':lambda v,k:S.ride(v)})
B5.PERC=PERC
OOH=[(300,1.0,100),(870,.3,150),(2240,.1,200)]; MM=[(250,1.0,80),(1200,.12,200)]
Hv=[1,.8,.6,.5,.4,.3,.22,.15,.1,.06]
sus=S.sustained
# name, renderer, gain, pan, reverb mix (None = no reverb)
NEW=[
('Soprano Saxophone',lambda f,d,v,k:sus(f,d,v,[1,.6,.5,.35,.25,.15,.1],atk=.05,rel=.15,vib=(5.5,.005,.3),slide=k.get('slide',0)),.85,.25,.25),
('Tenor Saxophone',lambda f,d,v,k:sus(f,d,v,[1,.8,.6,.45,.3,.2,.1],atk=.06,rel=.15,vib=(5,.006,.3),slide=k.get('slide',0)),.9,.4,.25),
('Baritone Saxophone',lambda f,d,v,k:sus(f,d,v,[1,.9,.7,.5,.3,.2],atk=.07,rel=.15,vib=(4.5,.003,.4)),.9,.5,.22),
('Bass Flute',lambda f,d,v,k:sus(f,d,v,[1,.3,.1],atk=.1,rel=.2,vib=(4.8,.005,.3),noise=.07),.9,-.3,.3),
('Recorder',lambda f,d,v,k:sus(f,d,v,[1,.2,.05,.02],atk=.03,rel=.08,vib=(0,0,0),noise=.02),.75,-.15,.25),
('Pan Flute',lambda f,d,v,k:sus(f,d,v,[1,.15,.05],atk=.08,rel=.15,vib=(5,.004,.3),noise=.12),.85,-.05,.3),
('Tin Whistle',lambda f,d,v,k:sus(f,d,v,[1,.3,.1,.03],atk=.04,rel=.1,vib=(5.5,.002,.3),noise=.03),.75,.35,.25),
('Harmonica',lambda f,d,v,k:S.reed2(f,d,v,[1,.8,.6,.5,.35,.25,.15,.1],atk=.06,rel=.12,vib=(5,.002,.3)),.8,.3,.2),
('Duduk',lambda f,d,v,k:sus(f,d,v,[1,.9,.7,.4,.3,.2,.1,.05],atk=.12,rel=.2,vib=(5.2,.006,.4),noise=.02,slide=k.get('slide',0)),.9,-.1,.35),
('Flugelhorn',lambda f,d,v,k:sus(f,d,v,[1,.6,.4,.25,.12,.06],atk=.08,rel=.15,vib=(5,.003,.4),swell=(.5,.3)),.85,.2,.28),
('Euphonium',lambda f,d,v,k:sus(f,d,v,[1,.8,.5,.3,.2,.1],atk=.1,rel=.2,vib=(4.5,.002,.5)),.85,.4,.25),
('Cornet',lambda f,d,v,k:sus(f,d,v,[1,.8,.6,.45,.3,.2,.1],atk=.05,rel=.12,vib=(5,.003,.4),swell=(.4,.2)),.8,.3,.28),
('Muted Trumpet',lambda f,d,v,k:sus(f,d,v,[1,.3,.9,.5,.7,.3,.4,.2],atk=.02,rel=.08,vib=(0,0,0)),.65,.15,.22),
('Trombone II',lambda f,d,v,k:sus(f,d,v,[1,.8,.7,.55,.4,.3,.2,.1],atk=.12,rel=.25,vib=(4.5,.002,.5),swell=(.4,.5)),.85,.5,.28),
('Violas II',lambda f,d,v,k:sus(f,d,v,Hv[:8],atk=.1,rel=.25,vib=(5,.004,.3),swell=(.45,.5)),.85,.1,.3),
('Cellos II',lambda f,d,v,k:sus(f,d,v,[1,.8,.6,.45,.3,.2,.12,.07],atk=.1,rel=.25,vib=(4.8,.004,.3),swell=(.45,.5)),.9,.4,.3),
('Tremolo Strings',lambda f,d,v,k:S.tremolo(sus(f,d,v,Hv[:8],atk=.1,rel=.3,vib=(0,0,0),swell=(.5,.4))),.8,-.45,.3),
('Erhu',lambda f,d,v,k:sus(f,d,v,[1,.7,.8,.5,.4,.25,.15,.1],atk=.1,rel=.2,vib=(5.8,.01,.2),noise=.03,slide=k.get('slide',0)),.85,.3,.3),
('Fiddle',lambda f,d,v,k:sus(f,d,v,Hv,atk=.05,rel=.15,vib=(6,.005,.2),noise=.02,slide=k.get('slide',0)),.85,-.35,.22),
('Mandolin',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.4,.25,.15],5,1,rel=.1,click=.04),.8,-.5,.2),
('Ukulele',lambda f,d,v,k:S.plucked(f,d,v,[1,.5,.25,.1],4,1,rel=.1,click=.04),.8,-.3,.2),
('Nylon Guitar',lambda f,d,v,k:S.plucked(f,d,v,[1,.6,.35,.2,.1,.05],2.8,.8,rel=.2,click=.05),.85,-.45,.25),
('Electric Guitar Clean',lambda f,d,v,k:S.plucked(f,d,v,[1,.5,.3,.15,.08],1.2,.3,rel=.3,click=.02),.8,.45,.3),
('Electric Bass',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.35,.15],1.5,.5,rel=.15,click=.02),.9,-.1,.15),
('Oud',lambda f,d,v,k:S.plucked(f,d,v,[1,.8,.5,.4,.25,.15,.1],2.2,.5,rel=.2,click=.05,slide=k.get('slide',0)),.85,-.2,.3),
('Sarod',lambda f,d,v,k:S.plucked(f,d,v,[1,.9,.7,.5,.4,.3,.2,.15],1.0,.25,rel=.3,buzz=1.8,click=.05,slide=k.get('slide',0)),.8,.2,.3),
('Veena',lambda f,d,v,k:S.plucked(f,d,v,[1,.8,.7,.5,.4,.3,.2],1.5,.3,rel=.3,buzz=2.0,click=.04,slide=k.get('slide',0)),.8,-.4,.3),
('Koto',lambda f,d,v,k:S.plucked(f,d,v,[1,.6,.4,.25,.15],3,.8,rel=.2,click=.08),.8,.4,.3),
('Harp II',lambda f,d,v,k:S.plucked(f,d,v,[1,.5,.25,.12,.06],1.4,.6,rel=.3,click=.03),.8,.7,.3),
('Electric Piano',lambda f,d,v,k:S.plucked(f,d,v,[1,.5,.12,.3],1.8,.6,ratios=[1,2,3,7],rel=.2,click=.02),.8,.15,.22),
('Pipe Organ',lambda f,d,v,k:sus(f,d,v,[1,.8,.5,.4,.3,.25,.2,.1],atk=.03,rel=.1,vib=(0,0,0),swell=(.9,.1)),.7,0.0,.4),
('Accordion',lambda f,d,v,k:S.reed2(f,d,v,[1,.8,.6,.5,.4,.3,.2,.12],atk=.04,rel=.08,vib=(5.5,.003,.2)),.8,-.2,.18),
('Harpsichord',lambda f,d,v,k:S.plucked(f,d,v,[1,.9,.8,.7,.55,.45,.3,.2],6,1,rel=.08,click=.05),.75,.1,.25),
('Music Box',lambda f,d,v,k:S.plucked(f,d,v,[1,.3,.15],3,.5,ratios=[1,2.76,5.4],rel=.3,click=.02),.6,.3,.3),
('Synth Pad',lambda f,d,v,k:S.reed2(f,d,v,[1/h for h in range(1,13)],atk=.4,rel=.8,vib=(0,0,0),swell=(.4,.8)),.7,0.0,.35),
('Synth Arpeggio',lambda f,d,v,k:sus(f,d,v,[1,0,.33,0,.2,0,.14],atk=.005,rel=.05,vib=(0,0,0),dec=6),.6,-.55,.3),
('Male Choir (Ooh)',lambda f,d,v,k:S.choir(f,d,v,form=OOH),.85,-.1,.4),
('Female Choir (Ooh)',lambda f,d,v,k:S.choir(f,d,v,form=OOH),.8,.1,.4),
('Solo Soprano',lambda f,d,v,k:S.choir(f,d,v,solo=True,atk=.12),.85,.05,.4),
('Solo Tenor',lambda f,d,v,k:S.choir(f,d,v,solo=True,atk=.12,form=[(650,1.0,150),(1080,.5,200),(2650,.2,300)]),.85,-.05,.35),
('Humming Voices',lambda f,d,v,k:S.choir(f,d,v,form=MM,atk=.4,rel=.8),.8,0.0,.4),
('Xylophone',lambda f,d,v,k:S.plucked(f,d,v,[1,.35,.1],9,2,ratios=[1,3.0,6.0],rel=.05,click=.05),.7,.3,.2),
('Kalimba',lambda f,d,v,k:S.plucked(f,d,v,[1,.3],3,1,ratios=[1,6.2],rel=.2,click=.05),.7,-.25,.25),
('Steel Drum',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.35,.15],1.6,.3,rel=.2,click=.03),.75,.35,.25),
('Handbells',lambda f,d,v,k:S.plucked(f,d,v,[1,.4,.3,.1],1.2,.3,ratios=[1,2.0,2.99,5.99],rel=.5),.55,.0,.35),
('Brush Snare',None,.45,-.05,None),('Hi-Hat',None,.45,.35,None),('Cajon',None,.7,.0,.12),('Congas',None,.7,.4,.12),
('Bongos',None,.5,-.4,None),('Djembe',None,.75,-.2,.12),('Shaker',None,.35,.45,None),('Wood Block',None,.45,-.5,None),
('Gong',None,.55,.0,.3),('Mridangam',None,.75,.15,.12),('Ghatam',None,.55,-.1,None),('Ride Cymbal',None,.5,.25,.2),
]
assert len(NEW)==57
ALL=B5.INS_ALL+NEW
assert len(ALL)==108 and len(set(n for n,*_ in ALL))==108
missing=[n for n,*_ in NEW if n not in P]; assert not missing,missing
total=B.total
def render(name,fn):
    if name in PERC:
        buf=np.zeros(total,np.float32)
        for s,_,kind,v,_k in P[name]:
            w=PERC[name](float(v),kind); a=int(B.TW(s)*SR); w=w[:total-a]; buf[a:a+len(w)]+=w
        return buf
    return B5.render(name,fn)
if __name__=='__main__':
    import soundfile as _sf, project_io
    from tests.fake_stream import make_engine
    from track import Track
    OUT=sys.argv[1]
    _o=_sf.write; project_io.sf.write=lambda f,a,sr,format=None,subtype=None,**k:_o(f,a,sr,format=format,subtype='PCM_16')
    e=make_engine(SR,64); bufs={}; t00=time.time(); samples=0
    for name,fn,gain,pan,rv in ALL:
        b=render(name,fn)
        pk=float(np.abs(b).max())
        if pk<=0: print('EMPTY',name); continue
        bufs[name]=b
    print('rendered in %.0fs'%(time.time()-t00),flush=True)
    for name,fn,gain,pan,rv in ALL:
        b=bufs[name]; b=b*(.6/max(np.abs(b).max(),1e-6)); nz=np.nonzero(b)[0]; a0,a1=int(nz[0]),int(nz[-1])+1
        samples+=a1-a0
        tk=Track(name,SR); tk.load_from_array(b[a0:a1].copy(),a0); tk.gain=gain; tk.pan=pan
        if rv is None: tk.effects.reverb.enabled=False
        else:
            tk.effects.reverb.enabled=True; tk.effects.reverb.room_size=.75; tk.effects.reverb.damping=.4; tk.effects.reverb.mix=rv
        e.add_track(tk)
    print('tracks',len(e.tracks),'audio RAM ~%.0f MB (float32)'%(samples*4/1e6))
    e.master_gain=0.1
    project_io.save_project(OUT,e)
    tracks,tr=project_io.load_project(OUT,SR)
    st=project_io.render_mix(tracks,SR,master_gain=.1,master_fx=None,extra_tail_sec=2.5)
    pk=float(np.abs(st).max()); print('probe peak at 0.1:',pk,flush=True)
    mg=round(0.1*.86/pk,3); e.master_gain=mg
    project_io.save_project(OUT,e)
    print('master_gain',mg,'size MB',os.path.getsize(OUT)/1e6)
