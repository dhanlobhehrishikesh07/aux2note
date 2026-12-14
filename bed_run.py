import sys, os, time, numpy as np
sys.path.insert(0,'/home/claude/arr'); sys.path.insert(0,'/home/claude/p2/aux2note/CODE')
import bed_slice as bs
SR=48000
W=[(0,14),(8,22),(16,30),(24,38),(32,46),(40,54),(48,62),(56,70),(64,78),(72,87)]
def stitch(kind):
    arrs=[np.load(f'/home/claude/arr/bedparts/{kind}_{i}.npy') for i in range(len(W))]
    nch=arrs[0].shape[1]; N=int(W[-1][0]*SR)+len(arrs[-1]); out=np.zeros((N,nch),np.float32)
    for k,(a,b) in enumerate(W):
        x=arrs[k] if k==len(W)-1 else arrs[k][:int((b-a)*SR)]; n=len(x); s=int(a*SR); w=np.ones(n,np.float32)
        if k>0: w[:int(3*SR)]=0.0; w[int(3*SR):int(6*SR)]=np.linspace(0,1,int(3*SR),dtype=np.float32)      # first 3 s warm up the room tail, then fade in
        if k<len(W)-1: w[n-int(3*SR):]=np.linspace(1,0,int(3*SR),dtype=np.float32)      # cross-fade out over the last 3 s of the overlap
        out[s:s+n]+=x*w[:,None]
    return out
if __name__=='__main__':
    kind,mg=sys.argv[1],float(sys.argv[2]); idxs=[int(i) for i in sys.argv[3].split(',')]; os.makedirs('/home/claude/arr/bedparts',exist_ok=True)
    for i in idxs:
        p=f'/home/claude/arr/bedparts/{kind}_{i}.npy'
        if os.path.exists(p): continue
        a,b=W[i]; np.save(p,bs.run(kind,'/home/claude/arr/RealSymphony_Orchestra72.llproj',a,b,mg))
