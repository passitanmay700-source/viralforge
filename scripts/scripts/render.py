#!/usr/bin/env python3
"""render.py PROJECT [--minutes 7.5] [--preview] [--music FILE] [--no-sfx] [--sfx-level 1.0] [--redo 3,7-9]
Renders shot by shot into PROJECT/shots/ and joins PROJECT/final.mp4 with the untouched voice-over. Finished shots are kept, so when it
prints PARTIAL just run the same command again. A shot is rendered again only when its entry in story.js changed (or with --redo)."""
import argparse,base64,hashlib,json,os,subprocess,sys,time
from common import studio,ff
ap=argparse.ArgumentParser();ap.add_argument('project');ap.add_argument('--minutes',type=float,default=7.5);ap.add_argument('--preview',action='store_true');ap.add_argument('--music');ap.add_argument('--no-sfx',action='store_true');ap.add_argument('--sfx-level',type=float,default=1.0);ap.add_argument('--redo',default='');ap.add_argument('--workers',type=int,default=max(1,min(4,os.cpu_count() or 1)));ap.add_argument('--part',default='',help=argparse.SUPPRESS)
a=ap.parse_args();P=a.project;T0=time.time();D=f'{P}/shots'+('_preview' if a.preview else '');os.makedirs(D,exist_ok=True)
redo=set()
for p in filter(None,a.redo.split(',')):
    x,_,y=p.partition('-');redo|=set(range(int(x),int(y or x)+1))
if not a.part and a.workers>1: # each worker takes every n-th shot; this process then only joins
    ps=[subprocess.Popen([sys.executable,os.path.abspath(__file__),P,'--minutes',str(a.minutes),'--redo',a.redo,'--part',f'{k}/{a.workers}',*(['--preview'] if a.preview else [])]) for k in range(a.workers)]
    if any([p.wait() for p in ps]): raise SystemExit('a render worker failed - see the message above')
    redo=set()
k0,kn=(int(x) for x in (a.part or '0/1').split('/'))
eng=''.join(hashlib.md5(open(os.path.join(r,f),'rb').read()).hexdigest() for r in[os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'engine')] for f in sorted(os.listdir(r)))
files=[];done=0;missing=[]
with studio(P) as g:
    m=g.evaluate('meta()');fps=m['fps'];n=m['n'];tot=round(m['length']*fps)
    keys=g.evaluate("(async()=>{const s=await import('/project/story.js');const f=(k,v)=>k=='sfx'||k=='sfxAuto'?undefined:typeof v=='function'?v.toString():v;const x=JSON.stringify([s.props,s.sets,s.poses,s.holds,s.faces,s.cast,s.default.aspect,s.default.fps,s.default.season],f)||'';return s.default.shots.map((q,i,a)=>JSON.stringify([q,a[i+1]?.t],f)+x)})()")
    bad=[b for b in g.evaluate('check()') if 'ERROR' in b or 'gap' in b or 'start at 0' in b]
    if bad: raise SystemExit('Fix story.js first:\n'+'\n'.join(bad))
    fd=0;plan=g.evaluate('sfxPlan()')
    import sfx
    miss=[] if a.no_sfx else sfx.problems(P,plan)
    if miss: raise SystemExit('\n'.join(miss))
    for i,(s,e,*_) in enumerate(m['shots']):
        f0,f1=round(s*fps),round(e*fps);h=hashlib.md5((keys[i]+eng+str((f0,f1))).encode()).hexdigest()[:10];fn=f'{D}/{i+1:04d}_{h}.mp4';files.append(fn)
        old=[x for x in os.listdir(D) if x.startswith(f'{i+1:04d}_') and x!=os.path.basename(fn)]
        if os.path.exists(fn) and i+1 not in redo: done+=f1-f0;continue
        if a.part and i%kn!=k0: continue
        if not a.part and a.workers>1:
            missing.append(f1-f0);continue
        if time.time()-T0>a.minutes*60:
            if a.part: sys.exit(0)
            print(f'PARTIAL {done}/{tot} frames ({done/tot:.0%}), {fd/(time.time()-T0):.1f} frames/s - run the same command again to continue');sys.exit(0)
        for x in old: os.remove(f'{D}/{x}')
        tmp=fn[:-4]+'.part.mp4'
        en=subprocess.Popen(['ffmpeg','-v','error','-y','-f','image2pipe','-framerate',str(fps),'-c:v','mjpeg','-i','-',*(['-vf','scale=iw/2:-2'] if a.preview else []),'-c:v','libx264','-preset','veryfast','-crf','17','-pix_fmt','yuv420p','-video_track_timescale','12800',tmp],stdin=subprocess.PIPE)
        for f in range(f0,f1): en.stdin.write(base64.b64decode(g.evaluate(f'frame({f/fps})').split(',')[1]))
        en.stdin.close()
        if en.wait(): raise SystemExit(f'encoder failed on shot {i+1}')
        os.replace(tmp,fn);done+=f1-f0;fd+=f1-f0
if a.part: sys.exit(0)
if missing:
    r=(time.time()-T0)/60;print(f'PARTIAL {done}/{tot} frames ({done/tot:.0%}), this run took {r:.1f} min - run the same command again to continue');sys.exit(0)
lst=f'{D}/list.txt';open(lst,'w').write(''.join(f"file '{os.path.abspath(f)}'\n" for f in files))
out=f'{P}/'+('preview.mp4' if a.preview else 'final.mp4');V=f'{P}/voice.wav';inp=['-f','concat','-safe',0,'-i',lst];L=tot/fps
if os.path.exists(V):
    inp+=['-i',V];fl=[f'[1:a]apad=whole_dur={L}[v]'];mix=['[v]'];k=2
    if a.music:
        inp+=['-stream_loop',-1,'-i',a.music];fl=[f'[1:a]apad=whole_dur={L},asplit[v][k]',f'[{k}:a]volume=0.16,atrim=0:{L},afade=t=out:st={max(0,L-2)}:d=2[mm]','[mm][k]sidechaincompress=threshold=0.03:ratio=5:attack=15:release=350[m]'];mix.append('[m]');k+=1
    if not a.no_sfx:
        sfx.build(P,plan,L,f'{P}/sfx.wav',a.sfx_level);inp+=['-i',f'{P}/sfx.wav'];fl.append(f'[{k}:a]anull[fx]');mix.append('[fx]');k+=1
    fl.append(f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0:duration=first[a]" if len(mix)==2 and not a.music else f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0:duration=first,alimiter=limit=0.97:level=false[a]" if len(mix)>1 else '[v]anull[a]')
    ff(*inp,'-filter_complex',';'.join(fl),'-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-b:a','256k','-t',L,'-movflags','+faststart',out)
else: ff(*inp,'-c','copy','-movflags','+faststart',out)
pr=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_packets','-select_streams','v','-show_entries','stream=nb_read_packets,width,height','-of','json',out]))['streams'][0]
ok=int(pr['nb_read_packets'])==tot;print(f"{'DONE' if ok else 'FRAME COUNT WRONG'} {out}  {pr['width']}x{pr['height']}  {L:.2f}s  {os.path.getsize(out)/1e6:.0f} MB")
