import sys, numpy as np, time, os
sys.path.insert(0,'/home/claude/arr'); sys.path.insert(0,'/home/claude/p/aux2note/CODE')
import build108 as B8, build51 as B5, build as B
import synth as S
from synth import SR
from analysis import END,BLOCKS,chord_at
from build import P,MEL,melody_part,block_part,bar_part,pitch_in,pitches
rg=B5.rng_; ST=END+3
hits,arp,pad,blk,pat,repluck=B8.hits,B8.arp,B8.pad,B8.blk,B8.pat,B8.repluck
sus=S.sustained; Hv=B8.Hv
# ---------- parts ----------
P['Shakuhachi']=melody_part(0,rg((48,96,.45)),slide=1.0)
P['Ney']=melody_part(12,rg((144,192,.45)),ornament=True)
P['Bass Oboe']=melody_part(-12,rg((192,240,.5)))
P['Eb Clarinet']=melody_part(0,rg((240,ST,.45)),'above')
P['Alto Clarinet']=blk(rg((96,144,.5)),lambda s,e,ch,l:[(s,e-s+.1,pitch_in(ch['pcs'][1],55,67),.6*l,{})])
P['Piccolo Trumpet']=melody_part(12,rg((240,ST,.4)))
P['Wagner Tuba']=blk(rg((192,ST,.55)),lambda s,e,ch,l:[(s,e-s+.1,pitch_in(ch['root'],40,51),.7*l,{}),(s,e-s+.1,pitch_in(ch['pcs'][2],45,56),.55*l,{})])
P['Sousaphone']=hits(rg((240,ST,.6)),lambda s,b,ch,l:[(s,1.4,pitch_in(ch['root'],28,39),.9*l,{})])
P['Solo Viola']=melody_part(0,rg((96,144,.5)),slide=.6)
P['Pizzicato Violins']=hits(rg((144,192,.5)),lambda s,b,ch,l:[(s+k,.3,q,.5*l,{}) for k in (1,2) for q in sorted(pitches(ch['pcs'],67,79))[:2]])
P['Pizzicato Cellos']=hits(rg((192,ST,.5)),lambda s,b,ch,l:[(s,.4,pitch_in(ch['root'],41,52),.9*l,{}),(s+1.5,.4,pitch_in(ch['pcs'][2],45,56),.6*l,{})])
P['Viola da Gamba']=melody_part(-12,rg((48,96,.45)),'below')
P['Banjo']=repluck(0,rg((192,240,.4)),per=.5,decay=.5)
P['Bouzouki']=repluck(0,rg((144,192,.4)),per=.5,decay=.5)
P['Charango']=arp(rg((48,96,.4)),60,84,[0,2,1,2,0,2],.5,.8,.6)
P['Rubab']=repluck(0,rg((0,48,.4)),per=1.0,decay=.5,slide=.5)
P['Pipa']=repluck(0,rg((240,ST,.4)),per=.25,decay=.75)
P['Shamisen']=[(s,min(d,.6),p,v*l,{'slide':.3}) for s,d,p,v in MEL for l in [rg((96,144,.4))(s)] if l>0]
P['Clavinet']=hits(rg((192,240,.4)),lambda s,b,ch,l:[(s+k,.25,q,.5*l,{}) for k in (1,2) for q in sorted(pitches(ch['pcs'],55,67))[:3]])
P['Toy Piano']=[(s,.3,p+12,v*l,{}) for s,d,p,v in MEL for l in [rg((192,240,.3))(s)] if l>0]
P['Honky-Tonk Piano']=hits(rg((240,ST,.5)),lambda s,b,ch,l:[(s+k,.5,q,.5*l,{}) for k in (1,2) for q in sorted(pitches(ch['pcs'],52,67))[:3]])
P['Reed Organ']=pad(rg((96,192,.4)),50,70,vel=.5)
P['Boys Choir']=melody_part(12,rg((240,ST,.5)))
P['Solo Alto']=melody_part(0,rg((48,96,.5)),slide=.3)
P['Solo Bass Voice']=blk(rg((192,ST,.5)),lambda s,e,ch,l:[(s,e-s+.1,pitch_in(ch['root'],36,50),.8*l,{})])
P['Crotales']=blk(rg((240,ST,.4)),lambda s,e,ch,l:[(s,2.5,pitch_in(ch['pcs'][2],84,96),.6*l,{})] if (s//6)%2==0 else [])
chimes=[]; rs=np.random.RandomState(5); sc=[q for q in range(86,102) if q%12 in {7,9,10,0,2,3,5}]
for bd in (96,192,240):
    for k in range(14): chimes.append((bd-.4+k*.12,4,int(sc[::-1][min(k,len(sc)-1)] if rs.rand()<.7 else rs.choice(sc)),.5,{}))
P['Wind Chimes']=chimes
P['Singing Bowl']=[(0,24,55,.6,{}),(96,24,55,.6,{}),(192,24,55,.6,{}),(END-2,24,43,.7,{})]
P['Taiko']=pat(rg((192,240,.5),(240,ST,.75)),[(0,'x',1.0)],None)+[]
P['Taiko']=[e for e in P['Taiko'] if int(e[0]//3)%2==0]
P['Dhol']=pat(rg((240,ST,.6)),[(0,'dagga',1.0),(1,'tilli',.5),(2,'tilli',.6),(2.5,'dagga',.6)],[(1.5,'tilli',.5),(2.25,'tilli',.5),(2.75,'dagga',.7)])
ft=[]
for bd,l in ((96,.5),(192,.6),(240,.7),(END-3,.8)):
    for k in range(6): ft.append((bd-3+k*.5,0,'x',l*(.4+.12*k),{}))
P['Floor Tom']=ft
P['Claves']=pat(rg((144,192,.35)),[(1,'x',.8),(2.5,'x',.6)])
P['Castanets']=pat(rg((240,ST,.35)),[(1,'x',.8),(2,'x',.6)])
# ---------- instruments ----------
NEW=[
('Shakuhachi',lambda f,d,v,k:sus(f,d,v,[1,.4,.15,.05],atk=.1,rel=.2,vib=(4.5,.008,.3),noise=.12,slide=k.get('slide',0)),.9,-.15,.3),
('Ney',lambda f,d,v,k:sus(f,d,v,[1,.5,.25,.1],atk=.07,rel=.15,vib=(5,.006,.25),noise=.08),.85,.25,.3),
('Bass Oboe',lambda f,d,v,k:sus(f,d,v,[1,.9,.8,.7,.5,.35,.2,.12],atk=.07,rel=.15,vib=(4.8,.004,.3)),.9,.3,.25),
('Eb Clarinet',lambda f,d,v,k:sus(f,d,v,[1,0,.5,0,.3,0,.2,0,.1],atk=.04,rel=.1,vib=(5.5,.003,.3)),.8,.4,.25),
('Alto Clarinet',lambda f,d,v,k:sus(f,d,v,[1,0,.6,0,.35,0,.2,0,.12],atk=.06,rel=.12,vib=(4.8,.003,.3)),.85,.2,.25),
('Piccolo Trumpet',lambda f,d,v,k:sus(f,d,v,[1,.9,.8,.7,.6,.5,.4,.3],atk=.04,rel=.1,vib=(5,.003,.3),swell=(.3,.2)),.7,.45,.28),
('Wagner Tuba',lambda f,d,v,k:sus(f,d,v,[1,.7,.5,.3,.2,.1],atk=.12,rel=.25,vib=(4.5,.002,.5)),.85,.5,.28),
('Sousaphone',lambda f,d,v,k:sus(f,d,v,[1,.8,.5,.3,.15],atk=.05,rel=.1,vib=(0,0,0)),.85,.65,.2),
('Solo Viola',lambda f,d,v,k:sus(f,d,v,Hv[:8],atk=.09,rel=.2,vib=(5.3,.006,.25),swell=(.45,.4),slide=k.get('slide',0)),.9,.05,.3),
('Pizzicato Violins',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.4,.2,.1],7,1,rel=.1,click=.03),.75,-.4,.2),
('Pizzicato Cellos',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.4,.2],6,1,rel=.1,click=.03),.85,.4,.2),
('Viola da Gamba',lambda f,d,v,k:sus(f,d,v,[1,.9,.8,.6,.5,.4,.3,.2],atk=.08,rel=.2,vib=(4.5,.003,.3),noise=.02),.85,.25,.3),
('Banjo',lambda f,d,v,k:S.plucked(f,d,v,[1,.8,.6,.45,.3,.2],4,.8,rel=.1,click=.08),.8,-.5,.2),
('Bouzouki',lambda f,d,v,k:S.plucked(f,d,v,[1,.8,.6,.4,.3,.2,.1],3,.6,rel=.15,click=.05),.8,-.3,.22),
('Charango',lambda f,d,v,k:S.plucked(f,d,v,[1,.6,.35,.2],3.5,.8,rel=.1,click=.05),.7,.35,.2),
('Rubab',lambda f,d,v,k:S.plucked(f,d,v,[1,.9,.7,.5,.4,.3,.2,.1],2,.4,rel=.2,buzz=1.2,click=.06,slide=k.get('slide',0)),.8,-.35,.28),
('Pipa',lambda f,d,v,k:S.plucked(f,d,v,[1,.9,.7,.5,.4,.3,.2],3,.6,rel=.1,buzz=1.0,click=.07),.8,.35,.25),
('Shamisen',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.8,.5,.6,.3,.3,.2],4,.8,rel=.1,buzz=1.5,click=.1,slide=k.get('slide',0)),.8,-.2,.2),
('Clavinet',lambda f,d,v,k:S.plucked(f,d,v,[1,.9,.8,.7,.5,.4,.3,.2],7,1.2,rel=.05,buzz=1.5,click=.04),.7,.1,.15),
('Toy Piano',lambda f,d,v,k:S.plucked(f,d,v,[1,.3,.15],6,1.5,ratios=[1,3.0,5.5],rel=.1,click=.06),.6,.3,.25),
('Honky-Tonk Piano',lambda f,d,v,k:(S.piano(f,d,v)+.8*S.piano(f*1.012,d,v)).astype(np.float32),.8,-.1,.2),
('Reed Organ',lambda f,d,v,k:S.reed2(f,d,v,[1,.7,.5,.4,.3,.2,.1],atk=.1,rel=.2,vib=(0,0,0)),.7,.0,.3),
('Boys Choir',lambda f,d,v,k:S.choir(f,d,v,atk=.1),.7,.15,.4),
('Solo Alto',lambda f,d,v,k:S.choir(f,d,v,solo=True,atk=.12,form=[(700,1.0,150),(1220,.5,200),(2600,.2,300)]),.85,-.1,.35),
('Solo Bass Voice',lambda f,d,v,k:S.choir(f,d,v,solo=True,atk=.15,form=[(500,1.0,120),(900,.5,200),(2400,.15,300)]),.85,.0,.35),
('Crotales',lambda f,d,v,k:S.plucked(f,d,v,[1,.5,.3,.15],.9,.3,ratios=[1,2.76,5.4,8.9],rel=.5,click=.02),.5,.3,.35),
('Wind Chimes',lambda f,d,v,k:S.plucked(f,d,v,[1,.5,.25],.9,.3,ratios=[1,2.76,5.4],rel=.5),.5,-.1,.35),
('Singing Bowl',lambda f,d,v,k:S.plucked(f,d,v,[1,.6,.3],.18,.05,ratios=[1,2.71,5.15],rel=3,click=0),.55,.0,.4),
('Taiko',None,.8,.0,.2),('Dhol',None,.75,.2,.12),('Floor Tom',None,.65,-.15,.2),('Claves',None,.4,-.4,None),('Castanets',None,.4,.4,None),
]
assert len(NEW)==33
B8.PERC.update({'Taiko':lambda v,k:S.taiko(v),'Dhol':lambda v,k:S.dhol(v,k),'Floor Tom':lambda v,k:S.floortom(v),
 'Claves':lambda v,k:S.claves(v),'Castanets':lambda v,k:S.castanets(v)})
ALL=B8.ALL+NEW
assert len(ALL)==141 and len(set(n for n,*_ in ALL))==141
missing=[n for n,*_ in NEW if n not in P]; assert not missing,missing
if __name__=='__main__':
    import soundfile as _sf, project_io
    from tests.fake_stream import make_engine
    from track import Track
    OUT=sys.argv[1]
    _o=_sf.write; project_io.sf.write=lambda f,a,sr,format=None,subtype=None,**k:_o(f,a,sr,format=format,subtype='PCM_16')
    e=make_engine(SR,64); bufs={}; t00=time.time(); samples=0
    for name,fn,gain,pan,rv in ALL:
        b=B8.render(name,fn)
        if float(np.abs(b).max())<=0: print('EMPTY',name); continue
        bufs[name]=b
    print('rendered in %.0fs'%(time.time()-t00),len(bufs),flush=True)
    for name,fn,gain,pan,rv in ALL:
        b=bufs[name]; b=b*(.6/max(np.abs(b).max(),1e-6)); nz=np.nonzero(b)[0]; a0,a1=int(nz[0]),int(nz[-1])+1
        samples+=a1-a0
        tk=Track(name,SR); tk.load_from_array(b[a0:a1].copy(),a0); tk.gain=gain; tk.pan=pan
        if rv is None: tk.effects.reverb.enabled=False
        else:
            tk.effects.reverb.enabled=True; tk.effects.reverb.room_size=.75; tk.effects.reverb.damping=.4; tk.effects.reverb.mix=rv
        e.add_track(tk)
    print('tracks',len(e.tracks),'audio RAM ~%.0f MB'%(samples*4/1e6))
    e.master_gain=0.1; project_io.save_project(OUT,e)
    tracks,tr=project_io.load_project(OUT,SR)
    st=project_io.render_mix(tracks,SR,master_gain=.1,master_fx=None,extra_tail_sec=2.5)
    pk=float(np.abs(st).max()); print('probe peak at .1:',pk,flush=True)
    mg=round(0.1*.86/pk,3); e.master_gain=mg; project_io.save_project(OUT,e)
    print('master_gain',mg,'size MB',os.path.getsize(OUT)/1e6)
