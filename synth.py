import numpy as np
from scipy.signal import lfilter
SR=48000
rng=np.random.RandomState(11)
def mtof(p): return 440.0*2**((p-69)/12.0)
def _t(n): return np.arange(n,dtype=np.float32)/SR
def _noise(n,k=0.65): return lfilter([1-k],[1,-k],rng.randn(n)).astype(np.float32)

CTX={'slide':0.}
def sustained(freq,dur,vel,harm,atk=.05,rel=.2,vib=(5.3,.004,.25),swell=(.7,.3),noise=0.,slide=0.,dec=0.):
    slide=slide or CTX['slide']
    n=int((dur+rel*1.5+.05)*SR); t=_t(n)
    vr,vd,vdel=vib
    f=freq*(1+vd*np.clip((t-vdel)/.3,0,1)*np.sin(2*np.pi*vr*t))
    if slide: f=f*2**(-slide/12*np.exp(-t/.07))
    ph=(2*np.pi*np.cumsum(f.astype(np.float64))/SR).astype(np.float32)
    b0,bt=swell; br=b0+(1-b0)*np.clip(t/bt,0,1)
    y=np.zeros(n,np.float32)
    for h,a in enumerate(harm,1):
        if a<=0 or freq*h>18000: continue
        y+=a*br**(h-1)*np.sin(h*ph)
    y/=np.sqrt(np.sum(np.square(harm)))
    env=np.sin(.5*np.pi*np.clip(t/atk,0,1))*np.where(t<dur,1.0,np.exp(-np.minimum(t-dur,0)*0-(np.maximum(t-dur,0))/(rel/3)))*np.exp(-dec*t)
    depth=min(.22,.3*dur)   # phrase shaping: long notes swell and relax like a bowed/blown note
    env=env*(1-depth*(1-np.sin(np.pi*np.clip(t/max(dur,1e-3),0,1))))
    if noise: y+=noise*_noise(n)
    return (y*env*vel).astype(np.float32)

def plucked(freq,dur,vel,harm,k0,k1,ratios=None,rel=.25,click=0.,buzz=0.,slide=0.,atk=.002):
    n=int((dur+rel*2)*SR); t=_t(n)
    f=freq*np.ones(n,np.float32)
    if slide: f=f*2**(-slide/12*np.exp(-t/.05))
    ph=(2*np.pi*np.cumsum(f.astype(np.float64))/SR).astype(np.float32)
    y=np.zeros(n,np.float32)
    for i,a in enumerate(harm,1):
        r=ratios[i-1] if ratios else i
        if freq*r>18000: continue
        y+=a*np.exp(-t*(k0+k1*i))*np.sin(r*ph)
    y/=np.sqrt(np.sum(np.square(harm)))
    if buzz: y=np.tanh(buzz*y)/np.tanh(buzz*.7)*.8
    if click: y+=click*_noise(n,.3)*np.exp(-t*220)
    env=np.clip(t/atk,0,1)*np.where(t<dur,1.0,np.exp(-(t-dur)/(rel/3)))
    return (y*env*vel).astype(np.float32)

FORM=[(800,1.0,170),(1150,.55,220),(2900,.25,350),(3500,.12,350)]
def choir(freq,dur,vel,atk=.25,rel=.5,form=None,solo=False):
    FORMX=form or FORM
    n=int((dur+rel*1.5)*SR); t=_t(n)
    y=np.zeros(n,np.float32)
    nh=int(min(30 if freq<150 else 14,16000//max(freq,1)))
    amps=[]
    for h in range(1,nh+1):
        fh=h*freq
        w=sum(A*np.exp(-((fh-F)/B)**2) for F,A,B in FORMX)+.03
        amps.append(w/h**.45)
    VO=[(0,1.3)] if solo else [(-7,0.),(0,1.3),(8,2.6)]
    for dt,vp in VO:
        f=freq*2**(dt/1200)*(1+(.006 if solo else .0035)*np.clip((t-.3)/.4,0,1)*np.sin(2*np.pi*5.4*t+vp))
        ph=(2*np.pi*np.cumsum(f.astype(np.float64))/SR).astype(np.float32)
        for h,a in enumerate(amps,1): y+=a*np.sin(h*ph+vp*h)
    y/=((1 if solo else 3)*np.sqrt(np.sum(np.square(amps))))
    y+=.012*_noise(n)
    env=np.sin(.5*np.pi*np.clip(t/atk,0,1))*np.where(t<dur,1.0,np.exp(-(t-dur)/(rel/3)))
    return (y*env*vel).astype(np.float32)

def piano(freq,dur,vel):
    n=int((dur+.6)*SR); t=_t(n); y=np.zeros(n,np.float32)
    for h,a in enumerate([1,.5,.3,.18,.1,.06,.04],1):
        if freq*h<SR/2-1000:
            d=np.exp(-t*(2.0+1.2*h)/(1+freq/700))
            y+=a*(np.sin(2*np.pi*freq*h*t)+.6*np.sin(2*np.pi*(freq*h+.35)*t))*d
    y/=1.6
    atk=np.minimum(t/.004,1); rel=np.ones(n,np.float32); r0=int(dur*SR)
    rel[r0:]=np.exp(-np.arange(n-r0)/SR*18)
    return (y*atk*rel*vel**1.2).astype(np.float32)

def timp(freq,vel):
    n=int(2.0*SR); t=_t(n)
    f=freq*(1+.35*np.exp(-t/.04)); ph=(2*np.pi*np.cumsum(f.astype(np.float64))/SR).astype(np.float32)
    y=np.zeros(n,np.float32)
    for r,a,d in [(1,1,2.6),(1.5,.5,3.5),(2.0,.4,4.5),(2.44,.25,5.5),(2.9,.15,6.5)]:
        y+=a*np.sin(r*ph)*np.exp(-t*d)
    y+=.35*_noise(n,.5)*np.exp(-t*70)
    return (y*vel*.6).astype(np.float32)

def bayan(vel,bend=0.):
    n=int(.5*SR); t=_t(n)
    f=92*(1+.9*np.exp(-t/.10)+bend*np.exp(-(t-.05).clip(0)/.15)*(t>.03))
    ph=(2*np.pi*np.cumsum(f.astype(np.float64))/SR).astype(np.float32)
    y=np.sin(ph)*np.exp(-t*9)+.25*np.sin(2*ph)*np.exp(-t*14)+.3*_noise(n,.5)*np.exp(-t*90)
    return (y*vel).astype(np.float32)
def dayan(vel,freq=196.,decay=14.):
    n=int(.45*SR); t=_t(n); y=np.zeros(n,np.float32)
    for r,a in [(1,1),(2.0,.55),(3.0,.35),(4.1,.2),(5.2,.1)]:
        y+=a*np.sin(2*np.pi*freq*r*t)*np.exp(-t*(decay+3*r))
    y+=.35*_noise(n,.2)*np.exp(-t*160)
    return (y*vel*.7).astype(np.float32)

# ---- extra percussion / effects ----
def _hp(x): return lfilter([1,-1],[1,-.45],x).astype(np.float32)
def triangle_(vel):
    n=int(1.6*SR); t=_t(n); y=np.zeros(n,np.float32)
    for r,a in [(1,1),(2.4,.6),(3.9,.4),(5.5,.25)]: y+=a*np.sin(2*np.pi*2900*r*t)*np.exp(-t*(2.5+r))
    return (y*vel*.35).astype(np.float32)
def tambourine(vel):
    n=int(.45*SR); t=_t(n); y=_hp(_noise(n,.1))*np.exp(-t*22)
    for f in (5200,6900,8300,9700): y+=.25*np.sin(2*np.pi*f*t+rng.rand()*6)*np.exp(-t*16)
    return (y*vel*.5).astype(np.float32)
def cymbal(dur,vel,swell=True):
    n=int((dur+2.5)*SR); t=_t(n); x=_hp(_noise(n,.05))
    if swell: env=np.where(t<dur,(t/dur)**2.2,np.exp(-(t-dur)*1.6))
    else: env=np.exp(-t*1.4)
    return (x*env*vel*.5).astype(np.float32)
def bassdrum(vel):
    n=int(.9*SR); t=_t(n); f=52+90*np.exp(-t/.035)
    ph=(2*np.pi*np.cumsum(f.astype(np.float64))/SR).astype(np.float32)
    return ((np.sin(ph)*np.exp(-t*7)+.2*_noise(n,.5)*np.exp(-t*90))*vel).astype(np.float32)
def dholak(vel,kind):
    n=int(.5*SR); t=_t(n)
    if kind=='ge':
        f=105+55*np.exp(-t/.05); ph=(2*np.pi*np.cumsum(f.astype(np.float64))/SR).astype(np.float32)
        y=np.sin(ph)*np.exp(-t*9)+.2*_noise(n,.5)*np.exp(-t*80)
    else:
        y=.7*np.sin(2*np.pi*390*t)*np.exp(-t*30)+.5*_hp(_noise(n,.2))*np.exp(-t*45)+.3*np.sin(2*np.pi*780*t)*np.exp(-t*40)
    return (y*vel*.8).astype(np.float32)
def manjira(vel):
    n=int(.6*SR); t=_t(n); y=np.zeros(n,np.float32)
    for f,a in [(4300,1),(6850,.7),(9900,.5),(12100,.3)]: y+=a*np.sin(2*np.pi*f*t)*np.exp(-t*(9+f/2500))
    y+=.3*_hp(_noise(n,.1))*np.exp(-t*120)
    return (y*vel*.25).astype(np.float32)
def vibes(freq,dur,vel):
    y=plucked(freq,dur,vel,[1,.25,.08],ratios=[1,3.9,9.1],k0=.8,k1=.3,rel=.6,click=.01)
    t=_t(len(y)); return (y*(1+.3*np.sin(2*np.pi*5.2*t))).astype(np.float32)

# ---- more percussion ----
def hihat(vel,open_=False):
    n=int((.35 if open_ else .07)*SR); t=_t(n); x=_hp(_hp(_noise(n,.05)))
    return (x*np.exp(-t*(12 if open_ else 55))*vel*.4).astype(np.float32)
def brush(vel):
    n=int(.3*SR); t=_t(n); x=_hp(_noise(n,.2)); env=np.sin(np.pi*np.clip(t/.3,0,1))**.7
    return (x*env*vel*.25).astype(np.float32)
def _tone(f0,n,bend,tau,decay):
    t=_t(n); f=f0*(1+bend*np.exp(-t/tau)); ph=(2*np.pi*np.cumsum(f.astype(np.float64))/SR).astype(np.float32)
    return np.sin(ph)*np.exp(-t*decay)
def cajon(vel,kind):
    n=int(.35*SR); t=_t(n)
    if kind=='low': y=_tone(72,n,.55,.03,13)+.2*_noise(n,.5)*np.exp(-t*60)
    else: y=.6*_hp(_noise(n,.15))*np.exp(-t*40)+.3*np.sin(2*np.pi*230*t)*np.exp(-t*30)
    return (y*vel).astype(np.float32)
def conga(vel,kind,f0=190):
    n=int(.45*SR); t=_t(n)
    if kind=='slap': y=.6*_hp(_noise(n,.15))*np.exp(-t*45)+.4*_tone(f0*1.6,n,.2,.02,28)
    elif kind=='open': y=_tone(f0,n,.25,.03,9)
    else: y=_tone(f0*1.1,n,.2,.02,22)
    return (y*vel*.8).astype(np.float32)
def djembe(vel,kind):
    n=int(.5*SR); t=_t(n)
    if kind=='bass': y=_tone(88,n,.8,.05,8)+.15*_noise(n,.5)*np.exp(-t*70)
    else: y=.6*_hp(_noise(n,.12))*np.exp(-t*38)+.4*_tone(330,n,.1,.02,26)
    return (y*vel).astype(np.float32)
def shaker(vel):
    n=int(.14*SR); t=_t(n); x=_hp(_noise(n,.1)); env=np.sin(np.pi*np.clip(t/.14,0,1))**1.5
    return (x*env*vel*.3).astype(np.float32)
def woodblock(vel):
    n=int(.2*SR); t=_t(n)
    return ((np.sin(2*np.pi*1380*t)*np.exp(-t*70)+.5*np.sin(2*np.pi*2210*t)*np.exp(-t*90))*vel*.6).astype(np.float32)
def gong(vel):
    n=int(6*SR); t=_t(n); y=np.zeros(n,np.float32)
    for f,a,d in [(80,1,.7),(137,.8,.9),(205,.6,1.2),(293,.5,1.5),(412,.3,2.0),(617,.2,2.6)]:
        y+=a*np.sin(2*np.pi*f*t+.5*np.sin(2*np.pi*(f*.013)*t))*np.exp(-t*d)
    y+=.15*_hp(_noise(n,.3))*np.clip(t/.6,0,1)*np.exp(-t*1.4)
    return (y*vel*.4).astype(np.float32)
def ride(vel):
    n=int(1.6*SR); t=_t(n)
    y=.35*_hp(_hp(_noise(n,.05)))*np.exp(-t*3)+.5*np.sin(2*np.pi*4300*t)*np.exp(-t*9)+.3*np.sin(2*np.pi*6100*t)*np.exp(-t*7)
    return (y*vel*.45).astype(np.float32)
def mridangam(vel,kind):
    n=int(.5*SR); t=_t(n)
    if kind=='thom': y=_tone(150,n,.35,.08,8)+.1*_noise(n,.5)*np.exp(-t*80)
    elif kind=='ta': y=.8*np.sin(2*np.pi*340*t)*np.exp(-t*34)+.3*np.sin(2*np.pi*680*t)*np.exp(-t*40)+.3*_hp(_noise(n,.2))*np.exp(-t*140)
    else: y=.7*np.sin(2*np.pi*290*t)*np.exp(-t*26)+.2*_noise(n,.3)*np.exp(-t*100)
    return (y*vel*.8).astype(np.float32)
def ghatam(vel):
    n=int(.3*SR); t=_t(n)
    return ((_tone(330,n,.5,.02,30)+.3*_hp(_noise(n,.2))*np.exp(-t*100))*vel*.8).astype(np.float32)
def tremolo(y,rate=11.,depth=.4):
    t=_t(len(y)); return (y*(1-depth+depth*np.abs(np.sin(np.pi*rate*t)))).astype(np.float32)
def reed2(freq,dur,vel,harm,**kw):
    a=sustained(freq,dur,vel,harm,**kw); b=sustained(freq*1.005,dur,vel,harm,**kw)
    return (.5*(a+b)).astype(np.float32)

def taiko(vel):
    n=int(1.8*SR); t=_t(n)
    return ((_tone(62,n,.8,.05,3.5)+.4*_tone(124,n,.5,.04,6)+.3*_noise(n,.5)*np.exp(-t*60))*vel*.8).astype(np.float32)
def dhol(vel,kind):
    n=int(.7*SR); t=_t(n)
    if kind=='dagga': y=_tone(78,n,.6,.05,7)+.25*_noise(n,.5)*np.exp(-t*70)
    else: y=.6*_hp(_noise(n,.15))*np.exp(-t*50)+.4*_tone(520,n,.1,.02,40)
    return (y*vel*.9).astype(np.float32)
def floortom(vel):
    n=int(1.0*SR); return (_tone(100,n,.5,.04,6)*vel*.8+.2*vel*_noise(n,.5)*np.exp(-_t(n)*70)).astype(np.float32)
def claves(vel):
    n=int(.12*SR); t=_t(n); return ((np.sin(2*np.pi*2500*t)*np.exp(-t*90)+.4*np.sin(2*np.pi*3400*t)*np.exp(-t*110))*vel*.6).astype(np.float32)
def castanets(vel):
    n=int(.12*SR); t=_t(n); y=_hp(_noise(n,.1))*np.exp(-t*160)+.5*np.sin(2*np.pi*1800*t)*np.exp(-t*80)
    y[int(.018*SR):]+=.6*y[:n-int(.018*SR)]
    return (y*vel*.4).astype(np.float32)

def snare(vel,kind='x'):
    n=int(.3*SR); t=_t(n)
    y=.7*_hp(_noise(n,.3))*np.exp(-t*20)+.5*np.sin(2*np.pi*190*t)*np.exp(-t*38)
    return (y*vel*.6).astype(np.float32)
def templeblock(vel,kind):
    f={'lo':620,'mid':820,'hi':1040}[kind]; n=int(.25*SR); t=_t(n)
    return ((np.sin(2*np.pi*f*t)*np.exp(-t*28)+.4*np.sin(2*np.pi*f*2.3*t)*np.exp(-t*45))*vel*.6).astype(np.float32)
def cabasa(vel):
    n=int(.1*SR); t=_t(n); return (_hp(_hp(_noise(n,.05)))*np.exp(-t*35)*(1-np.exp(-t*300))*vel*.4).astype(np.float32)
def guiro(vel):
    n=int(.4*SR); y=np.zeros(n,np.float32)
    for i,tt in enumerate(np.linspace(0,.28,9)):
        a=int(tt*SR); m=int(.03*SR); tk=_hp(_noise(m,.1))*np.exp(-_t(m)*120)*(1-.04*i)
        y[a:a+m]+=tk[:n-a]
    return (y*vel*.45).astype(np.float32)
def oceandrum(dur,vel):
    n=int((dur+1.5)*SR); t=_t(n); x=lfilter([.12],[1,-.88],rng.randn(n)).astype(np.float32)
    env=np.where(t<dur,np.sin(.5*np.pi*np.clip(t/dur,0,1))**2,np.exp(-(t-dur)*2.5))
    return (x*env*vel*.9).astype(np.float32)
def sleigh(vel):
    a=tambourine(vel*.6); b=manjira(vel*1.4); m=max(len(a),len(b)); y=np.zeros(m,np.float32); y[:len(a)]+=a; y[:len(b)]+=b; return y
