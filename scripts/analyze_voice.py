#!/usr/bin/env python3
"""analyze_voice.py PROJECT VOICE_FILE  -> PROJECT/voice.wav (untouched timing) + voice.json (length, mouth envelope, pauses, time of every script sentence).
Reads PROJECT/script.txt. The recording is never cut, padded or rearranged."""
import json,os,re,sys
import numpy as np
from common import ff
proj,src=sys.argv[1:3]
ff('-i',src,'-vn','-ac',2,'-ar',48000,f'{proj}/voice.wav')
ff('-i',src,'-vn','-ac',1,'-ar',16000,f'{proj}/.v16.wav')
import wave
w=wave.open(f'{proj}/.v16.wav');x=np.frombuffer(w.readframes(1<<30),np.int16)/32768;L=len(x)/16000;w.close()  # Windows: close before later removal
hop=160;n=len(x)//hop;r=np.sqrt((x[:n*hop].reshape(n,hop)**2).mean(1)+1e-12)
k=np.ones(5)/5;r=np.convolve(r,k,'same');db=20*np.log10(r+1e-9)
hi=np.percentile(db,90);lo=np.percentile(db,4);th=max(hi-26,lo+min(10,(hi-lo)*.3))
env=np.clip(r/np.percentile(r,93),0,1);env[db<th]=0
quiet=db<th;P=[];i=0
while i<n:
    if quiet[i]:
        j=i
        while j<n and quiet[j]: j+=1
        if (j-i)>=11: P.append([i/100,j/100])
        i=j
    else: i+=1
start=P[0][1] if P and P[0][0]<.05 else 0.;end=P[-1][0] if P and P[-1][1]>L-.06 else L
inner=[p for p in P if p[0]>start+.05 and p[1]<end-.02]
txt=open(f'{proj}/script.txt',encoding='utf-8').read()
txt=re.sub(r'(?m)^\s*#.*$','',txt);sents=[s.strip() for s in re.split(r'(?<=[.!?…])["”’)]*\s+|\n+',txt) if s.strip()]
words=None
try: # real word times when a local speech model is available
    from faster_whisper import WhisperModel
    segs,_=WhisperModel('small',compute_type='int8').transcribe(f'{proj}/.v16.wav',word_timestamps=True);words=[[q.start,q.end,q.word.strip()] for s in segs for q in s.words]
except Exception: pass
norm=lambda s:re.sub(r'[^a-z0-9]','',s.lower())
def syl(s): return sum(max(1,len(re.findall(r'[aeiouy]+',t))) for t in re.findall(r"[a-z']+|\d",s.lower()))+.6*len(re.findall(r'[,;:—-]',s))+.8
out=[]
if words:
    import difflib
    A=[norm(t) for s in sents for t in s.split()];B=[norm(q[2]) for q in words];m={}
    for a,b,c in difflib.SequenceMatcher(None,A,B,autojunk=False).get_matching_blocks():
        for d in range(c): m[a+d]=b+d
    ratio=len(m)/max(1,len(A));i=0
    for s in sents:
        c=len(s.split());h=[m[j] for j in range(i,i+c) if j in m];i+=c
        out.append([words[h[0]][0],words[h[-1]][1],s] if h else [None,None,s])
    for j,o in enumerate(out):
        if o[0] is None: o[0]=out[j-1][1] if j else start;o[1]=next((q[0] for q in out[j+1:] if q[0] is not None),end)
    how=f'speech model, {ratio:.0%} of script words heard'
else: # match sentence ends to real pauses (dynamic programming on speech time)
    w8=np.array([syl(s) for s in sents],float);cum=np.cumsum(w8)/w8.sum()
    sp=np.cumsum(~quiet)/100;S0=sp[min(n-1,int(start*100))];tot=sp[min(n-1,int(end*100))]-S0
    N=len(sents)-1;C=[(p[0],p[1],p[1]-p[0],(sp[min(n-1,int(p[0]*100))]-S0)/tot) for p in inner]
    if N and len(C)>=N:
        INF=1e18;D=np.full((N,len(C)),INF);B=np.zeros((N,len(C)),int)
        cost=lambda s,j:((C[j][3]-cum[s])*tot/1.1)**2-2.6*min(C[j][2],.9)
        for j in range(len(C)): D[0,j]=cost(0,j)
        for s in range(1,N):
            best=INF;bi=0
            for j in range(s,len(C)):
                if D[s-1,j-1]<best: best,bi=D[s-1,j-1],j-1
                exp=w8[s]/w8.sum()*tot;got=(C[j][3]-C[bi][3])*tot
                D[s,j]=best+cost(s,j)+.6*((got-exp)/max(.6,exp))**2;B[s,j]=bi
        j=int(D[N-1].argmin());cut=[]
        for s in range(N-1,-1,-1): cut.append(j);j=B[s,j]
        cut=cut[::-1];a=start
        for s,q in zip(sents,cut): out.append([a,C[q][0],s]);a=C[q][1]
        out.append([a,end,sents[-1]])
    else:
        a=start
        for s,q in zip(sents,cum): b=start+(end-start)*q;out.append([a,b,s]);a=b
    how='sentence lengths matched to the pauses (no speech model here)'
rate=len(txt.split())/max(1,(end-start))*60
json.dump({'length':round(L,3),'speech':[round(start,2),round(end,2)],'method':how,'pauses':[[round(a,2),round(b,2)] for a,b in P],'sentences':[[round(a,2),round(b,2),s] for a,b,s in out],'words':words,'env':[round(float(v),2) for v in env]},open(f'{proj}/voice.json','w'),ensure_ascii=False)
os.remove(f'{proj}/.v16.wav')
print(f'length {L:.2f}s  speech {start:.2f}-{end:.2f}s  {len(P)} pauses  {rate:.0f} words/min\nalignment: {how}')
if not 95<rate<230: print('WARNING: that speaking rate is unusual - check that the recording matches script.txt')
for a,b,s in out: print(f'{a:8.2f} {b:8.2f}  {s}')
