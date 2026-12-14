import re, glob, os, numpy as np, soundfile as sf
from scipy.signal import resample_poly
SR=48000
NOTE=re.compile(r'(?:^|[_\-])([A-Ga-g]#?)(-?\d)(?=[_\-.]|$)')
LAYER_NUM=re.compile(r'[_\-]v[l]?(\d)(?=[_\-.]|$)',re.I)
DYN={'ppp':0,'pp':1,'p':2,'soft':2,'mp':3,'med':4,'medium':4,'mf':5,'f':6,'loud':6,'hard':6,'ff':7,'fff':8}
DYN_RE=re.compile(r'[_\-](ppp|pp|p|soft|mp|medium|med|mf|f|loud|hard|ff|fff)(?=\d?[_\-.]|$)',re.I)
NN={'C':0,'C#':1,'D':2,'D#':3,'E':4,'F':5,'F#':6,'G':7,'G#':8,'A':9,'A#':10,'B':11}
def load_mono(fp):
    x,sr=sf.read(fp,dtype='float32',always_2d=True); x=x.mean(axis=1)
    return resample_poly(x,SR,sr).astype(np.float32) if sr!=SR else x
def f0(x,lo=30,hi=2000,start=.3,win=32768):
    seg=x[int(start*SR):int(start*SR)+win]
    if len(seg)<8192 or np.abs(seg).max()<1e-5: return None
    seg=seg-seg.mean(); n=len(seg); F=np.fft.rfft(seg*np.hanning(n),2*n); ac=np.fft.irfft(np.abs(F)**2)[:n]
    a=int(SR/hi); b=min(int(SR/lo),n//2); k=a+int(np.argmax(ac[a:b])); return SR/k
def timp_base(x):
    seg=x[int(.15*SR):int(.15*SR)+65536]
    if len(seg)<16384: return None
    sp=np.abs(np.fft.rfft(seg*np.hanning(len(seg)))); fr=np.fft.rfftfreq(len(seg),1/SR); m=(fr>60)&(fr<400); f_=fr[m]; a=sp[m]
    peaks=[]
    for i in np.argsort(a)[::-1]:
        if a[i]<.3*a.max(): break
        if all(abs(f_[i]-p)>8 for p in peaks): peaks.append(f_[i])
        if len(peaks)==6: break
    return min(peaks) if peaks else None
def files_in(dirs,pattern=None):
    out=[]
    for d in ([dirs] if isinstance(dirs,str) else dirs):
        for ext in ('wav','flac'): out+=glob.glob(os.path.join(d,'**','*.'+ext),recursive=True)
    out=sorted(set(out)); return [f for f in out if (pattern is None or re.search(pattern,os.path.basename(f)))]
def layer_of(b):
    m=LAYER_NUM.search(b)
    if m: return int(m.group(1))
    d=DYN_RE.search(b); return DYN[d.group(1).lower()] if d else 0
class Bank:
    """pitched multisample bank"""
    def __init__(self,dirs,rel=.25,pattern=None,note_from_f0=False,f0range=(40,1500),fold=None,maxn=None,off_override=None):
        self.rel=rel; self.fold=fold; items=[]; files=files_in(dirs,pattern)
        for fp in files:
            b=os.path.basename(fp); m=NOTE.search(re.sub(r'^([A-Ga-g])s(\d)$',r'\1#\2',os.path.splitext(b)[0]))
            if not note_from_f0 and not m: continue
            nom=12*(int(m.group(2))+1)+NN[m.group(1).upper()] if m else None
            items.append((nom,layer_of(b),fp))
        data={}; offs=[]; det={}
        for nom,layer,fp in items:
            x=load_mono(fp); data[fp]=x
            fr=(timp_base(x) if note_from_f0=='timp' else f0(x,*f0range)) if (note_from_f0 or len(offs)<14) else None
            if note_from_f0: det[fp]=int(round(69+12*np.log2(fr/440))) if fr else None
            elif fr and nom is not None: offs.append(round(69+12*np.log2(fr/440))-nom)
        off=0
        if offs and not note_from_f0:
            med=float(np.median(offs)); off=12*round(med/12) if abs(med-12*round(med/12))<2 else 0
        if off_override is not None: off=off_override
        self.off=off; layers=sorted(set(l for _,l,_ in items)); self.lmap={l:i for i,l in enumerate(layers)}; self.nL=max(1,len(layers))
        rms={}; notes={}
        for nom,layer,fp in items:
            midi=det.get(fp) if note_from_f0 else (nom+off)
            if midi is None: continue
            x=data[fp]; seg=x[int(.2*SR):int(1.5*SR)]; r=float(np.sqrt((seg**2).mean()))+1e-9; rms[(fp)]=(r,layer,midi)
        ref={l:np.median([r for r,ll,_ in rms.values() if ll==l]) for l in layers}
        for fp,(r,layer,midi) in rms.items():
            notes.setdefault(midi,{}).setdefault(self.lmap[layer],[]).append((data[fp]*(ref[layer]/r)**.8).astype(np.float32))
        self.notes=notes; self.keys=np.array(sorted(notes)); self.rrc={}; self.n=len(items)
    def pick(self,midi,vel):
        k=int(self.keys[np.argmin(np.abs(self.keys-midi))]); L=self.notes[k]
        li=int(round(np.clip(vel/.9,0,1)*(self.nL-1))); li=min(L,key=lambda q:abs(q-li)); arr=L[li]
        c=self.rrc.get((k,li),0); self.rrc[(k,li)]=c+1; return k,arr[c%len(arr)]
    def note(self,midi,dur,vel):
        if self.fold:
            lo,hi=self.fold
            while midi<lo-3: midi+=12
            while midi>hi+3: midi-=12
        k,x=self.pick(midi,vel); ratio=2**((midi-k)/12.0); need=int((dur+self.rel*2.5)*SR); nsrc=int(need*ratio)+8
        if nsrc>len(x):
            a,b=int(.35*len(x)),int(.8*len(x)); loop=x[a:b]; xf=int(.08*SR); body=x[:b]
            while len(body)<nsrc+xf:
                body=np.concatenate([body[:-xf],body[-xf:]*np.linspace(1,0,xf,dtype=np.float32)+loop[:xf]*np.linspace(0,1,xf,dtype=np.float32),loop[xf:]])
            x=body
        n=min(need,int((len(x)-4)/ratio)); pos=np.arange(n)*ratio; i=pos.astype(np.int64); t=(pos-i).astype(np.float32)
        p0,p1,p2,p3=x[np.maximum(i-1,0)],x[i],x[i+1],x[i+2]
        y=p1+.5*t*(p2-p0+t*(2*p0-5*p1+4*p2-p3+t*(3*(p1-p2)+p3-p0)))
        ti=np.arange(n); d=dur*SR
        env=np.where(ti<d,1.0,np.exp(-(ti-d)/(self.rel*SR/3.0))).astype(np.float32)*np.minimum(1,ti/(.004*SR)).astype(np.float32)
        return y*env
    def render(self,events,total):
        buf=np.zeros(total,np.float32)
        for s,d,p,v in sorted(events,key=lambda e:e[0]):
            a=int(s*SR)
            if a>=total: continue
            w=self.note(p,max(d,.08),v)[:total-a]; buf[a:a+len(w)]+=w*(.12+.88*min(v,1.0)**1.2)
        return buf
class OneShot:
    """unpitched one-shot samples (drums, cymbals, shakers ...)"""
    def __init__(self,dirs,include=None,exclude=None,maxlen=None):
        files=files_in(dirs); self.s={}
        for fp in files:
            b=os.path.basename(fp).lower()
            if include and not any(t in b for t in include): continue
            if exclude and any(t in b for t in exclude): continue
            x=load_mono(fp)
            if maxlen: x=x[:int(maxlen*SR)]
            self.s.setdefault(layer_of(os.path.basename(fp)),[]).append(x)
        self.n=sum(len(v) for v in self.s.values()); self.layers=sorted(self.s); self.rr={}
        if self.n:
            rm=[float(np.sqrt((x[:int(.5*SR)]**2).mean()))+1e-9 for v in self.s.values() for x in v]; ref=np.median(rm)
            for l in self.s: self.s[l]=[(x*(ref/(float(np.sqrt((x[:int(.5*SR)]**2).mean()))+1e-9))**.7).astype(np.float32) for x in self.s[l]]
    def hit(self,vel):
        li=self.layers[int(round(np.clip(vel/.9,0,1)*(len(self.layers)-1)))]; arr=self.s[li]; c=self.rr.get(li,0); self.rr[li]=c+1
        return arr[c%len(arr)]
    def render(self,events,total,fade=None):
        buf=np.zeros(total,np.float32)
        for s,d,v in events:
            a=int(s*SR)
            if a>=total: continue
            w=self.hit(v).copy()
            if fade is not None:                 # held sounds (swells, ocean drum): cut at the note length with a fade
                n=int((d+fade)*SR); w=w[:n]; k=min(len(w),int(fade*SR)); w[len(w)-k:]*=np.linspace(1,0,k,dtype=np.float32)
            w=w[:total-a]; buf[a:a+len(w)]+=w*(.15+.85*min(v,1.0)**1.2)
        return buf
