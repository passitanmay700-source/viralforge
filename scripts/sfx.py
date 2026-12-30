#!/usr/bin/env python3
"""sfx.py PROJECT [--list]  -> PROJECT/sfx.wav, the sound-effects track (render.py calls this by itself).
Looks for a sound first in PROJECT/sfx/ (the user's own files, any format, file name = sound name), then in this skill's sfx/ folder."""
import glob,json,os,subprocess,sys,wave
import numpy as np
from common import ROOT
SR=48000
def find(P,n):
    for d in(f'{P}/sfx',f'{ROOT}/sfx'):
        m=[f for f in glob.glob(f'{glob.escape(d)}/{glob.escape(n)}.*') if f.rsplit('.',1)[1].lower() in('wav','mp3','ogg','m4a','flac','aac','aif','aiff')]
        if m: return m[0]
def load(f):
    x=np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',f,'-ac','1','-ar',str(SR),'-f','f32le','-']),np.float32).copy();return x
def names(P): return sorted({os.path.splitext(os.path.basename(f))[0] for d in(f'{ROOT}/sfx',f'{P}/sfx') for f in glob.glob(d+'/*.*') if not f.endswith(('.json','.txt'))})
def problems(P,plan): return sorted({f"shot {e['shot']}: no sound called '{e['name']}'" for e in plan['ev']+plan['bed'] if not find(P,e['name'])})
def voice(P,n):
    if not os.path.exists(f'{P}/voice.wav'): return np.zeros((n,2),np.float32)
    w=wave.open(f'{P}/voice.wav');v=np.frombuffer(w.readframes(1<<30),np.int16).reshape(-1,w.getnchannels())/32768;v=v[:n].astype(np.float32);return np.pad(v,((0,n-len(v)),(0,0)))
def build(P,plan,length,out,level=1.0):
    n=int(round(length*SR));T=np.zeros(n,np.float32);B=np.zeros(n,np.float32);C={};g=lambda k:C.setdefault(k,None) if C.get(k) is not None else C.__setitem__(k,load(find(P,k))) or C[k]
    v=voice(P,n);on=np.abs(v).max(1);loud=np.sqrt((v[on>.02]**2).mean()) if (on>.02).any() else .12
    for e in sorted(plan['ev'],key=lambda e:e['t']):
        x=g(e['name'])
        if e.get('max') and len(x)>e['max']*SR:
            x=x[:int(e['max']*SR)].copy();k=min(len(x),int(.12*SR));x[-k:]*=np.linspace(1,0,k)
        i=int(e['t']*SR);m=min(len(x),n-i)
        if m>0: T[i:i+m]+=x[:m]*e['gain']
    # neighbouring shots with the same background become one continuous bed
    run=[]
    for b in sorted(plan['bed'],key=lambda b:(b['name'],b['t'])):
        if run and run[-1]['name']==b['name'] and b['t']-run[-1]['end']<2.6: run[-1]['end']=max(run[-1]['end'],b['end']);run[-1]['gain']=max(run[-1]['gain'],b['gain'])
        else: run.append(dict(b))
    for b in run:
        x=g(b['name']);i,j=int(b['t']*SR),min(n,int((b['end']+.25)*SR));m=j-i
        if m<SR//10: continue
        y=np.tile(x,m//len(x)+1)[:m].copy();k=min(m//2,int(.3*SR));y[:k]*=np.linspace(0,1,k);y[-k:]*=np.linspace(1,0,k);B[i:j]+=y*b['gain']
    # effects sit under the voice and dip a little more while someone speaks
    w=int(.12*SR);h=480;q=on[:n//h*h].reshape(-1,h).max(1);tgt=np.where(q>loud*.35,.55,1.0);s=np.empty_like(tgt);c=1.
    for i,t in enumerate(tgt): c+=(t-c)*(.35 if t<c else .045);s[i]=c
    d=np.interp(np.arange(n),np.arange(len(s))*h+h/2,s) if len(s) else np.ones(n)
    y=(T*3.2+B*.6)*d*loud*level;pk=np.abs(v).max(1)+np.abs(y);room=np.clip((.97-np.abs(v).max(1))/np.maximum(np.abs(y),1e-6),0,1);y=y*np.where(pk>.97,room,1)
    k=min(n,int(.4*SR));y[-k:]*=np.linspace(1,0,k)
    o=np.repeat((np.clip(y,-1,1)*32767).astype(np.int16)[:,None],2,1);f=wave.open(out,'w');f.setnchannels(2);f.setsampwidth(2);f.setframerate(SR);f.writeframes(o.tobytes());f.close()
if __name__=='__main__':
    P=sys.argv[1]
    if '--list' in sys.argv: print('\n'.join(names(P)));sys.exit()
    from common import studio
    with studio(P) as s: plan=s.evaluate('sfxPlan()');L=s.evaluate('meta().length')
    bad=problems(P,plan)
    if bad: raise SystemExit('\n'.join(bad))
    build(P,plan,L,f'{P}/sfx.wav');print(f"{P}/sfx.wav  {sum(1 for e in plan['ev'] if not e.get('auto'))} placed effects, {sum(1 for e in plan['ev'] if e.get('auto'))} automatic footsteps, {len(plan['bed'])} background pieces")
