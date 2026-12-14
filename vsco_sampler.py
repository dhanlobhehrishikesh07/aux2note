import re, glob, os, numpy as np, soundfile as sf
from scipy.signal import resample_poly
SR=48000; ROOT='/tmp/vsco/'
NOTE=re.compile(r'(?:^|_)([A-G]#?)(-?\d)(?=_|\.)')
VL=re.compile(r'_v(\d)(?=_|\.)'); DYN=re.compile(r'_(ppp|pp|p|mp|mf|f|ff|fff)(?=_|\.)',re.I); RR=re.compile(r'(?:rr|RR|_)(\d)(?=_|\.|$)')
DYN_ORDER=['ppp','pp','p','mp','mf','f','ff','fff']; NN={'C':0,'C#':1,'D':2,'D#':3,'E':4,'F':5,'F#':6,'G':7,'G#':8,'A':9,'A#':10,'B':11}
def f0(x,sr=SR,lo=30,hi=2000):
    seg=x[int(.6*sr):int(.6*sr)+32768]
    if len(seg)<16384 or np.abs(seg).max()<1e-5: return None
    seg=seg-seg.mean(); n=len(seg); F=np.fft.rfft(seg*np.hanning(n),2*n); ac=np.fft.irfft(np.abs(F)**2)[:n]
    a=int(sr/hi); b=min(int(sr/lo),n//2); k=a+int(np.argmax(ac[a:b])); return sr/k
class Bank:
    def __init__(self,folder,rel=.2,calib=True):
        self.rel=rel; self.notes={}; files=sorted(glob.glob(ROOT+folder+'/*.wav')); items=[]
        for fp in files:
            b=os.path.basename(fp); m=NOTE.search(b)
            if not m: continue
            midi=12*(int(m.group(2))+1)+NN[m.group(1)]
            v=VL.search(b); d=DYN.search(b)
            layer=int(v.group(1)) if v else (DYN_ORDER.index(d.group(1).lower()) if d else 0)
            items.append((midi,layer,fp))
        layers=sorted(set(l for _,l,_ in items)); self.lmap={l:i for i,l in enumerate(layers)}; self.nL=len(layers)
        offs=[]; data={}
        for midi,layer,fp in items:
            x,sr=sf.read(fp,dtype='float32',always_2d=True); x=x.mean(axis=1)
            if sr!=SR: x=resample_poly(x,SR,sr).astype(np.float32)
            data[fp]=x
            if calib and len(offs)<14:
                fr=f0(x)
                if fr: offs.append(round(69+12*np.log2(fr/440))-midi)
        off=0
        if offs:
            med=float(np.median(offs)); off=12*round(med/12) if abs(med-12*round(med/12))<2 else 0
        self.off=off
        # per-layer RMS normalisation so register changes don't jump in level
        rms={}
        for midi,layer,fp in items:
            x=data[fp]; seg=x[int(.2*SR):int(1.5*SR)]; rms[(midi,layer)]=float(np.sqrt((seg**2).mean()))+1e-9
        ref={l:np.median([r for (m,ll),r in rms.items() if ll==l]) for l in layers}
        for midi,layer,fp in items:
            x=data[fp]*(ref[layer]/rms[(midi,layer)])**.8
            self.notes.setdefault(midi+off,{}).setdefault(self.lmap[layer],[]).append(x.astype(np.float32))
        self.keys=np.array(sorted(self.notes)); self.rrc={}
    def pick(self,midi,vel):
        k=int(self.keys[np.argmin(np.abs(self.keys-midi))]); L=self.notes[k]
        li=int(round(np.clip(vel,0,1)*(self.nL-1))); li=min(L,key=lambda q:abs(q-li)); arr=L[li]
        c=self.rrc.get((k,li),0); self.rrc[(k,li)]=c+1; return k,li,arr[c%len(arr)]
    def note(self,midi,dur,vel):
        k,li,x=self.pick(midi,vel); ratio=2**((midi-k)/12.0)
        need=int((dur+self.rel*2.5)*SR); nsrc=int(need*ratio)+8
        if nsrc>len(x):            # hold past the recording: loop the steady middle with a cross-fade
            a,b=int(.35*len(x)),int(.8*len(x)); loop=x[a:b]; xf=int(.08*SR); body=x[:b]
            while len(body)<nsrc+xf: 
                seg=loop.copy(); seg[:xf]=body[-xf:]*np.linspace(1,0,xf)+seg[:xf]*np.linspace(0,1,xf) if False else seg[:xf]
                body=np.concatenate([body[:-xf],body[-xf:]*np.linspace(1,0,xf,dtype=np.float32)+loop[:xf]*np.linspace(0,1,xf,dtype=np.float32),loop[xf:]])
            x=body
        n=min(need,int((len(x)-4)/ratio)); pos=np.arange(n)*ratio; i=pos.astype(np.int64); t=(pos-i).astype(np.float32)
        p0,p1,p2,p3=x[np.maximum(i-1,0)],x[i],x[i+1],x[i+2]
        y=p1+.5*t*(p2-p0+t*(2*p0-5*p1+4*p2-p3+t*(3*(p1-p2)+p3-p0)))
        d=dur*SR; ti=np.arange(n)
        env=np.where(ti<d,1.0,np.exp(-(ti-d)/(self.rel*SR/3.0))).astype(np.float32)
        env*=np.minimum(1,ti/(.004*SR)).astype(np.float32)
        return y*env
    def render(self,events,total):
        buf=np.zeros(total,np.float32)
        for s,d,p,v in sorted(events,key=lambda e:e[0]):
            w=self.note(p,max(d,.08),v); a=int(s*SR)
            if a>=total: continue
            w=w[:total-a]; buf[a:a+len(w)]+=w*(.12+.88*min(v,1.0)**1.2)
        return buf
