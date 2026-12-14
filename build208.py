import sys, numpy as np, time, os, json
sys.path.insert(0,'/home/claude/arr'); sys.path.insert(0,'/home/claude/p/aux2note/CODE')
import build_final as BF, build141 as X, build108 as B8, build51 as B5, build as B
import synth as S
from synth import SR
from analysis import END,BLOCKS,chord_at,L as LH,R as RH
from build import P,MEL,melody_part,pitch_in,pitches
rg=B5.rng_; ST=END+3
hits,arp,blk,pat,repluck=B8.hits,B8.arp,B8.blk,B8.pat,B8.repluck
sus=S.sustained; Hv=B8.Hv
def pi(pc,lo): return pitch_in(pc,lo,lo+11)
def pad2(levels,lo,idx=(0,1,2),vel=.55,extra=.2):
    return blk(levels,lambda s,e,ch,l:[(s,e-s+extra,pi(ch['pcs'][i%3],lo+3*i),vel*l,{}) for i in idx])
# register plan like a real orchestra: LOW phrases carried by cellos/horn/clarinet(chalumeau)/bassoon,
# HIGH phrases by violins/flute/soprano, TUTTI (192-240) with octaves spread from -24 to +24
# ================= STRINGS =================
P['Violins I B (Divisi)']=melody_part(12,rg((192,ST,.55)),'below')
P['Violins II B (Divisi)']=melody_part(0,rg((192,ST,.5)),'above')
P['Violas B']=blk(rg((96,ST,.5)),lambda s,e,ch,l:[(s,e-s+.15,pi(ch['root'],50),.65*l,{}),(s,e-s+.15,pi(ch['pcs'][2],55),.55*l,{})])
P['Cellos B']=melody_part(-12,rg((192,ST,.55)),'below')
P['Basses B (Low Octave)']=hits(rg((240,ST,.6)),lambda s,b,ch,l:[(s,2.6,pi(ch['root'],24),.9*l,{})])
P['Violins Tremolo High']=pad2(rg((240,ST,.4)),72,vel=.5)
P['Violas Tremolo']=pad2(rg((144,192,.45)),55,vel=.5)
P['Violins Sul Ponticello']=pad2(rg((0,48,.3),(96,144,.3)),64,vel=.5)
P['Violins Harmonics']=[(s,d,p+24,v*l,{}) for s,d,p,v in MEL for l in [rg((240,ST,.35))(s)] if l>0 and d>=1.9]
P['Violas Col Legno']=hits(rg((96,144,.4)),lambda s,b,ch,l:[(s+k,.2,q,.6*l,{}) for k in (1,2) for q in sorted(pitches(ch['pcs'],55,66))[:2]])
P['Cellos Col Legno']=hits(rg((144,192,.4)),lambda s,b,ch,l:[(s+k,.2,pi(ch['pcs'][2 if k==1 else 1],41),.6*l,{}) for k in (1,2)])
P['Solo Double Bass']=melody_part(-24,rg((48,96,.5)),slide=.3)
# ================= WOODWINDS =================
P['Flute II']=melody_part(12,rg((0,96,.45),(192,ST,.55)),'below')
P['Oboe II']=melody_part(0,rg((96,192,.5)),'below')
P['Clarinet II']=blk(rg((96,192,.5)),lambda s,e,ch,l:[(s,e-s+.1,pi(ch['pcs'][2],55),.55*l,{})])
P['Bassoon II']=hits(rg((192,ST,.6)),lambda s,b,ch,l:[(s+k,.45,pi(ch['pcs'][1+(b%2)],40),.8*l,{}) for k in (1,2)])
P['Solo Oboe']=melody_part(0,rg((0,48,.5)),slide=.3)
P['Solo Clarinet (Chalumeau)']=melody_part(-12,rg((96,120,.55),(168,192,.55)),slide=.3)
P['Solo Bassoon']=melody_part(-12,rg((144,168,.55)))
P['Heckelphone']=melody_part(-12,rg((240,ST,.45)),'below')
P['Basset Horn']=blk(rg((144,192,.5)),lambda s,e,ch,l:[(s,e-s+.1,pi(ch['pcs'][1],55),.6*l,{})])
# ================= BRASS =================
P['Horn III']=blk(rg((192,ST,.55)),lambda s,e,ch,l:[(s,e-s+.2,pi(ch['pcs'][2],46),.6*l,{})])
P['Horn IV']=blk(rg((192,ST,.55)),lambda s,e,ch,l:[(s,e-s+.2,pi(ch['root'],38),.65*l,{})])
P['Solo Horn']=melody_part(-12,rg((96,120,.55),(168,192,.55)))
P['Trumpet III']=melody_part(0,rg((240,ST,.5)),'above')
P['Solo Trumpet']=melody_part(0,rg((120,168,.45)))
P['Trombone III']=blk(rg((192,240,.6)),lambda s,e,ch,l:[(s,e-s+.1,pi(ch['root'],40),.65*l,{})])
P['Tuba II (Contrabass)']=hits(rg((240,ST,.6)),lambda s,b,ch,l:[(s,2.6,pi(ch['root'],22),.9*l,{})])
P['Mellophone']=blk(rg((192,240,.5)),lambda s,e,ch,l:[(s,e-s+.1,pi(ch['pcs'][1],52),.6*l,{})])
P['Alto Horn']=melody_part(0,rg((240,ST,.5)),'below')
# ================= PERCUSSION / MALLETS =================
sn=[]
for bd,l in ((96,.45),(192,.6),(240,.7),(END-6,.7)):
    for k in range(int(5.5/.125)): sn.append((bd-5.5+k*.125,0,'x',l*(.25+.75*k/44),{}))
sn+= [(b*3+k,0,'x',.45*v,{}) for b in range(int(END//3)+1) for k in (1,2) for v in [rg((240,ST,.5))(b*3)] if v>0]
P['Snare Drum']=sn
P['Timpani II']=hits(rg((240,ST,.5)),lambda s,b,ch,l:[(s+2,1.2,pi(ch['pcs'][2],40),.8*l,{})] if b%2==0 else [])
P['Piatti (Crash Cymbals)']=[(b*3,0,'x',v*.6,{}) for b in range(int(END//3)+1) for v in [rg((240,ST,.6))(b*3)] if v>0 and b%4==0]
P['Tam-Tam']=[(192,0,'g',.7,{}),(240,0,'g',.8,{}),(END-.5,0,'g',1.0,{})]
P['Marimba II (Low)']=arp(rg((192,240,.45)),36,64,[0,1,2,1,2,1],.5,.8,.6)
P['Sleigh Bells']=pat(rg((192,ST,.35)),[(0,'x',.8),(1,'x',.5),(2,'x',.6)])
mt=[]; sc=sorted((q for q in range(84,110) if q%12 in {7,9,10,0,2,3,6}),reverse=True)
for bd in (96,192,240):
    for k,q in enumerate(sc[:16]): mt.append((bd+k*.1,2,q,.5*(1-k/20),{}))
P['Mark Tree']=mt
P['Temple Blocks']=pat(rg((96,144,.35)),[(1,'mid',.8),(2,'hi',.7),(2.5,'lo',.6)])
P['Cabasa']=pat(rg((240,ST,.3)),[(0,'x',.8),(1.5,'x',.6)])
P['Guiro']=pat(rg((192,240,.3)),[(0,'x',.8),(1.5,'x',.6)])
# ================= KEYS / PLUCKED =================
P['Piano II (Low Octave)']=[(a,b-a,p-12,.75*l,{}) for a,b,p,v in LH for l in [rg((96,ST,.5))(a)] if l>0]
P['Piano III (High Octave)']=[(a,b-a,p+12,.75*l,{}) for a,b,p,v in RH for l in [rg((192,ST,.5))(a)] if l>0]
P['Harp III (Bass Harp)']=arp(rg((96,192,.5)),36,64,[0,1,2,1,2,1],.5,1.8,.6)
P['Dulcimer']=repluck(0,rg((96,144,.4)),per=.5,decay=.5)
P['Cimbalom']=repluck(0,rg((240,ST,.35)),per=.25,decay=.7)
P['Lute']=arp(rg((0,48,.4)),48,67,[0,1,2,1],.75,1.4,.6)
def ng2(s,b,ch,l):
    ev=[(s,1.4,pi(ch['root'],40),.8*l,{})]; tri=sorted(pitches(ch['pcs'],55,67))[:3]
    for k in (1,2):
        for i,q in enumerate(tri): ev.append((s+k+i*.04,1.1,q,.55*l,{}))
    return ev
P['Nylon Guitar II']=hits(rg((192,240,.45)),ng2)
P['Sitar (Jhala)']=hits(rg((240,ST,.35)),lambda s,b,ch,l:[(s+k*.25,.4,67,(.8 if k%4==0 else .5)*l,{}) for k in range(12)])
# ================= VOICES =================
P['Sopranos (Aah)']=melody_part(12,rg((192,ST,.55)))
P['Altos (Aah)']=melody_part(0,rg((192,ST,.5)),'below')
P['Tenors (Aah)']=melody_part(-12,rg((240,ST,.5)))
P['Basses (Aah)']=blk(rg((192,ST,.55)),lambda s,e,ch,l:[(s,e-s+.2,pi(ch['root'],36),.75*l,{})])
P['Boy Soprano Solo']=melody_part(12,rg((144,192,.45)),slide=.3)
P['Solo Mezzo-Soprano']=melody_part(0,rg((96,144,.45)))
P['Solo Baritone']=melody_part(-12,rg((240,ST,.5)))
P['Vocalise Choir']=pad2(rg((48,144,.35)),55,vel=.5)
P["Children's Choir"]=melody_part(12,rg((144,192,.35)))
P['Monks (Chant Drone)']=blk(rg((0,96,.3)),lambda s,e,ch,l:[(s,e-s+.3,pi(ch['root'],43),.7*l,{}),(s,e-s+.3,pi(ch['pcs'][2],50),.55*l,{})])
# ================= SYNTH / COLOUR =================
P['Synth Strings']=pad2(rg((96,ST,.35)),50,vel=.5)
P['Synth Brass']=hits(rg((240,ST,.4)),lambda s,b,ch,l:[(s,1.2,q,.6*l,{}) for q in sorted(pitches(ch['pcs'],55,67))[:3]] if b%2==0 else [])
P['Bass Synth (Sub)']=hits(rg((240,ST,.35)),lambda s,b,ch,l:[(s,2.5,pi(ch['root'],24),.9*l,{})])
P['Ambient Pad (Shimmer)']=pad2(rg((0,96,.3)),60,idx=(1,2),vel=.5)
P['Theremin']=melody_part(12,rg((144,192,.35)),slide=.8)
P['Ondes Martenot']=melody_part(0,rg((48,96,.35)),slide=.6)
P['Glass Harmonica']=blk(rg((240,ST,.4)),lambda s,e,ch,l:[(s,e-s+.3,pi(ch['pcs'][2],72),.6*l,{}),(s,e-s+.3,pi(ch['pcs'][1],76),.5*l,{})])
P['Hang Drum']=arp(rg((96,144,.4)),55,79,[0,2,1,2,0,1],.5,1.0,.6)
P['Ocean Drum']=[(0,0,('s',12.0),.6,{})]+[(bd-6,0,('s',6.0),.6,{}) for bd in (96,192,240)]
# ---------- renderers ----------
FORM_T=[(650,1.0,150),(1080,.5,200),(2650,.2,300)]; FORM_A=[(700,1.0,150),(1220,.5,200),(2600,.2,300)]
FORM_B=[(550,1.0,130),(1000,.5,200),(2500,.15,300)]; FORM_BS=[(500,1.0,120),(900,.5,200),(2400,.15,300)]
FORM_CH=[(400,1.0,100),(800,.5,150)]
saw=lambda n:[1/h for h in range(1,n+1)]
NEW=[
('Violins I B (Divisi)',lambda f,d,v,k:sus(f,d,v,Hv,atk=.07,rel=.2,vib=(5.5,.004,.25),swell=(.5,.4),noise=.01),.9,-.5,.3),
('Violins II B (Divisi)',lambda f,d,v,k:sus(f,d,v,Hv,atk=.08,rel=.2,vib=(5.3,.004,.3),swell=(.5,.4),noise=.01),.85,-.2,.3),
('Violas B',lambda f,d,v,k:sus(f,d,v,Hv[:8],atk=.1,rel=.25,vib=(5,.004,.3),swell=(.45,.5)),.85,.2,.3),
('Cellos B',lambda f,d,v,k:sus(f,d,v,[1,.8,.6,.45,.3,.2,.12,.07],atk=.1,rel=.25,vib=(4.8,.004,.3),swell=(.45,.5)),.9,.45,.3),
('Basses B (Low Octave)',lambda f,d,v,k:sus(f,d,v,[1,.7,.4,.25,.12],atk=.1,rel=.25,vib=(4.5,.002,.4)),.9,.6,.25),
('Violins Tremolo High',lambda f,d,v,k:S.tremolo(sus(f,d,v,Hv[:6],atk=.1,rel=.3,vib=(0,0,0),swell=(.5,.4)),13,.45),.7,-.6,.3),
('Violas Tremolo',lambda f,d,v,k:S.tremolo(sus(f,d,v,Hv[:8],atk=.1,rel=.3,vib=(0,0,0),swell=(.5,.4)),12,.45),.75,.0,.3),
('Violins Sul Ponticello',lambda f,d,v,k:sus(f,d,v,[.6,.9,.9,.8,.8,.7,.7,.6,.5,.4,.3],atk=.2,rel=.3,vib=(0,0,0),noise=.03,swell=(.6,.6)),.6,-.35,.35),
('Violins Harmonics',lambda f,d,v,k:sus(f,d,v,[1,.04],atk=.15,rel=.4,vib=(5,.003,.3)),.55,-.3,.4),
('Violas Col Legno',lambda f,d,v,k:S.plucked(f,d,v,[1,.8,.6,.4,.3],20,2,rel=.05,click=.15),.7,.2,.2),
('Cellos Col Legno',lambda f,d,v,k:S.plucked(f,d,v,[1,.8,.6,.4,.3],20,2,rel=.05,click=.15),.75,.4,.2),
('Solo Double Bass',lambda f,d,v,k:sus(f,d,v,[1,.8,.5,.35,.2,.1],atk=.1,rel=.25,vib=(4.5,.004,.3),slide=k.get('slide',0)),.9,.55,.25),
('Flute II',lambda f,d,v,k:sus(f,d,v,[1,.35,.12,.05,.02],atk=.06,rel=.15,vib=(5,.006,.3),noise=.05),.85,-.1,.3),
('Oboe II',lambda f,d,v,k:sus(f,d,v,[1,.9,.8,.6,.4,.3,.2,.12],atk=.05,rel=.15,vib=(5.5,.005,.25)),.8,-.05,.28),
('Clarinet II',lambda f,d,v,k:sus(f,d,v,[1,0,.5,0,.3,0,.2,0,.1],atk=.05,rel=.15,vib=(5,.003,.3)),.8,.25,.28),
('Bassoon II',lambda f,d,v,k:sus(f,d,v,[1,.8,.6,.4,.3,.2,.1],atk=.03,rel=.1,vib=(4.5,.002,.3)),.85,.45,.25),
('Solo Oboe',lambda f,d,v,k:sus(f,d,v,[1,.9,.8,.6,.4,.3,.2,.12],atk=.05,rel=.15,vib=(5.5,.006,.2),slide=k.get('slide',0)),.9,-.15,.3),
('Solo Clarinet (Chalumeau)',lambda f,d,v,k:sus(f,d,v,[1,0,.6,0,.4,0,.25,0,.12],atk=.06,rel=.15,vib=(5,.004,.3),slide=k.get('slide',0)),.9,.2,.3),
('Solo Bassoon',lambda f,d,v,k:sus(f,d,v,[1,.8,.6,.4,.3,.2,.1],atk=.05,rel=.15,vib=(4.8,.005,.3)),.9,.4,.28),
('Heckelphone',lambda f,d,v,k:sus(f,d,v,[1,.9,.8,.65,.5,.35,.2],atk=.07,rel=.15,vib=(4.8,.004,.3)),.8,.35,.28),
('Basset Horn',lambda f,d,v,k:sus(f,d,v,[1,0,.6,0,.35,0,.2],atk=.07,rel=.15,vib=(4.8,.003,.3)),.8,.3,.28),
('Horn III',lambda f,d,v,k:sus(f,d,v,[1,.6,.4,.3,.2,.1,.05],atk=.15,rel=.3,vib=(4.5,.002,.4),swell=(.35,.6)),.8,.5,.3),
('Horn IV',lambda f,d,v,k:sus(f,d,v,[1,.6,.4,.3,.2,.1,.05],atk=.15,rel=.3,vib=(4.5,.002,.4),swell=(.35,.6)),.8,.6,.3),
('Solo Horn',lambda f,d,v,k:sus(f,d,v,[1,.6,.4,.3,.2,.1,.05],atk=.1,rel=.25,vib=(4.8,.003,.4),swell=(.4,.4),slide=k.get('slide',0)),.9,.5,.3),
('Trumpet III',lambda f,d,v,k:sus(f,d,v,[1,.9,.8,.7,.6,.5,.4,.3,.2,.12],atk=.06,rel=.12,vib=(5,.003,.4),swell=(.3,.2)),.7,.2,.3),
('Solo Trumpet',lambda f,d,v,k:sus(f,d,v,[1,.9,.8,.7,.6,.5,.4,.3,.2,.12],atk=.06,rel=.12,vib=(5,.004,.4),swell=(.35,.2)),.8,.15,.3),
('Trombone III',lambda f,d,v,k:sus(f,d,v,[1,.8,.7,.55,.4,.3,.2,.1],atk=.12,rel=.25,vib=(4.5,.002,.5),swell=(.4,.5)),.8,.55,.28),
('Tuba II (Contrabass)',lambda f,d,v,k:sus(f,d,v,[1,.8,.5,.3,.15],atk=.08,rel=.2,vib=(4.2,.001,.5)),.85,.7,.22),
('Mellophone',lambda f,d,v,k:sus(f,d,v,[1,.7,.5,.35,.2,.1],atk=.08,rel=.15,vib=(5,.003,.4)),.8,.4,.28),
('Alto Horn',lambda f,d,v,k:sus(f,d,v,[1,.7,.45,.3,.15,.08],atk=.08,rel=.2,vib=(4.8,.003,.4)),.8,.35,.28),
('Snare Drum',None,.5,-.1,.15),('Timpani II',lambda f,d,v,k:S.timp(f,v),.9,.15,.25),('Piatti (Crash Cymbals)',None,.5,.0,.3),
('Tam-Tam',None,.6,.0,.35),('Marimba II (Low)',lambda f,d,v,k:S.plucked(f,d,v,[1,.4,.1],4,1.5,ratios=[1,3.93,9.2],rel=.1,click=.03),.8,.3,.2),
('Sleigh Bells',None,.3,.5,.2),
('Mark Tree',lambda f,d,v,k:S.plucked(f,d,v,[1,.5,.25],.9,.3,ratios=[1,2.76,5.4],rel=.4),.4,.0,.35),
('Temple Blocks',None,.5,-.4,.15),('Cabasa',None,.35,.45,None),('Guiro',None,.4,-.45,.12),
('Piano II (Low Octave)',lambda f,d,v,k:S.piano(f,d,v),.9,-.1,.2),('Piano III (High Octave)',lambda f,d,v,k:S.piano(f,d,v),.9,.1,.2),
('Harp III (Bass Harp)',lambda f,d,v,k:S.plucked(f,d,v,[1,.5,.25,.12,.06],1.4,.6,rel=.3,click=.03),.8,.55,.3),
('Dulcimer',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.5,.3,.2],3,.7,rel=.15,click=.05),.75,-.3,.25),
('Cimbalom',lambda f,d,v,k:S.plucked(f,d,v,[1,.8,.6,.4,.3,.2],4,.8,rel=.1,click=.1),.7,.3,.25),
('Lute',lambda f,d,v,k:S.plucked(f,d,v,[1,.6,.4,.25,.15,.08],2.8,.7,rel=.2,click=.05),.8,-.4,.25),
('Nylon Guitar II',lambda f,d,v,k:S.plucked(f,d,v,[1,.6,.35,.2,.1,.05],2.8,.8,rel=.2,click=.05),.8,-.5,.25),
('Sitar (Jhala)',lambda f,d,v,k:S.plucked(f,d,v,[1,.9,.8,.7,.6,.5,.45,.4,.3,.25],2.2,.25,rel=.2,buzz=3.0,click=.05),.7,-.2,.25),
('Sopranos (Aah)',lambda f,d,v,k:S.choir(f,d,v,atk=.15),.8,-.15,.4),
('Altos (Aah)',lambda f,d,v,k:S.choir(f,d,v,atk=.15,form=FORM_A),.8,-.05,.4),
('Tenors (Aah)',lambda f,d,v,k:S.choir(f,d,v,atk=.15,form=FORM_T),.8,.1,.4),
('Basses (Aah)',lambda f,d,v,k:S.choir(f,d,v,atk=.2,form=FORM_BS),.8,.2,.4),
('Boy Soprano Solo',lambda f,d,v,k:S.choir(f,d,v,solo=True,atk=.1),.8,-.1,.4),
('Solo Mezzo-Soprano',lambda f,d,v,k:S.choir(f,d,v,solo=True,atk=.12,form=FORM_A),.85,.0,.35),
('Solo Baritone',lambda f,d,v,k:S.choir(f,d,v,solo=True,atk=.15,form=FORM_B),.85,.1,.35),
('Vocalise Choir',lambda f,d,v,k:S.choir(f,d,v,atk=.5,rel=.8),.7,.0,.45),
("Children's Choir",lambda f,d,v,k:S.choir(f,d,v,atk=.12),.7,.15,.4),
('Monks (Chant Drone)',lambda f,d,v,k:S.choir(f,d,v,atk=.4,rel=.8,form=FORM_CH),.7,.0,.45),
('Synth Strings',lambda f,d,v,k:S.reed2(f,d,v,saw(12),atk=.5,rel=.8,vib=(0,0,0),swell=(.4,.8)),.65,.0,.3),
('Synth Brass',lambda f,d,v,k:sus(f,d,v,[1/h**.7 for h in range(1,11)],atk=.05,rel=.15,vib=(0,0,0),swell=(.4,.3)),.6,.3,.25),
('Bass Synth (Sub)',lambda f,d,v,k:sus(f,d,v,[1,.4,.2],atk=.02,rel=.2,vib=(0,0,0)),.8,.0,None),
('Ambient Pad (Shimmer)',lambda f,d,v,k:S.reed2(f,d,v,[1,.3,.15,.1,.05],atk=1.0,rel=1.5,vib=(0,0,0),swell=(.4,1.0)),.6,.0,.45),
('Theremin',lambda f,d,v,k:sus(f,d,v,[1,.1,.05],atk=.1,rel=.2,vib=(6,.02,.2),slide=k.get('slide',0)),.7,.2,.3),
('Ondes Martenot',lambda f,d,v,k:sus(f,d,v,[1,.4,.3,.2],atk=.08,rel=.2,vib=(5.5,.008,.2),slide=k.get('slide',0)),.7,-.2,.3),
('Glass Harmonica',lambda f,d,v,k:sus(f,d,v,[1,.1,.03],atk=.3,rel=.5,vib=(0,0,0)),.6,.0,.45),
('Hang Drum',lambda f,d,v,k:S.plucked(f,d,v,[1,.7,.4,.15],1.8,.4,ratios=[1,2.0,2.99,4.2],rel=.3,click=.02),.7,.3,.3),
('Ocean Drum',None,.5,.0,.4),
]
assert len(NEW)==67,len(NEW)
B8.PERC.update({
 'Snare Drum':lambda v,k:S.snare(v),'Piatti (Crash Cymbals)':lambda v,k:S.cymbal(1.0,v,swell=False),
 'Tam-Tam':lambda v,k:(lambda w:np.interp(np.arange(0,len(w)-1,.75),np.arange(len(w)),w).astype(np.float32))(S.gong(v)),
 'Sleigh Bells':lambda v,k:S.sleigh(v),'Temple Blocks':lambda v,k:S.templeblock(v,k),'Cabasa':lambda v,k:S.cabasa(v),
 'Guiro':lambda v,k:S.guiro(v),'Ocean Drum':lambda v,k:S.oceandrum(k[1],v)})
ALL=X.ALL+NEW
assert len(ALL)==208 and len(set(n for n,*_ in ALL))==208
miss=[n for n,*_ in NEW if n not in P]; assert not miss,miss
if __name__=='__main__':
    import soundfile as _sf, project_io
    from tests.fake_stream import make_engine
    from track import Track
    OUT=sys.argv[1]; FMT=sys.argv[2] if len(sys.argv)>2 else 'FLAC'
    _o=_sf.write; project_io.sf.write=lambda f,a,sr,format=None,subtype=None,**k:_o(f,a,sr,format=FMT,subtype='PCM_16')
    BDS=BF.BD; TW=B.TW; total=B.total; ts=np.arange(total,dtype=np.float32)/SR
    curve=np.ones(total,np.float32)
    for b in BDS:
        tb=TW(b); curve+=.22*np.clip((ts-(tb-3))/3,0,1)*(ts<tb); curve+=.22*np.exp(-np.clip(ts-tb,0,None)/.7)*(ts>=tb)
    e=make_engine(SR,64); t00=time.time(); samples=0
    for name,fn,gain,pan,rv in ALL:
        b=B8.render(name,fn); pk=float(np.abs(b).max())
        if pk<=0: print('EMPTY',name,flush=True); continue
        b=(b*(.6/pk)*curve).astype(np.float32); nz=np.nonzero(b)[0]; a0,a1=int(nz[0]),int(nz[-1])+1; samples+=a1-a0
        tk=Track(name,SR); tk.load_from_array(b[a0:a1].copy(),a0); tk.gain=gain; tk.pan=pan
        if rv is None: tk.effects.reverb.enabled=False
        else: tk.effects.reverb.enabled=True; tk.effects.reverb.room_size=.75; tk.effects.reverb.damping=.4; tk.effects.reverb.mix=rv
        e.add_track(tk); del b
    print('rendered in %.0fs tracks %d RAM ~%.0f MB'%(time.time()-t00,len(e.tracks),samples*4/1e6),flush=True)
    e.master_gain=0.1; project_io.save_project(OUT,e)
    tracks,tr=project_io.load_project(OUT,SR)
    st=project_io.render_mix(tracks,SR,master_gain=.1,master_fx=None,extra_tail_sec=3.0)
    pk=float(np.abs(st).max()); print('loaded',len(tracks),'probe peak at .1:',pk,'size MB %.0f'%(os.path.getsize(OUT)/1e6),flush=True)
    open('/home/claude/arr/_mg208.txt','w').write(str(round(0.1*.88/pk,3)))
