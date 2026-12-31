#!/usr/bin/env python3
"""storyboard.py PROJECT [--check] [--shots 3,7-9]  -> PROJECT/storyboard/board_01.jpg ... (one real frame per shot, with number, time and the words spoken)"""
import base64,io,os,shutil,sys
from PIL import Image,ImageDraw,ImageFont
from common import studio,ROOT
from sfx import problems
proj=sys.argv[1];only=None
if '--shots' in sys.argv:
    only=set()
    for p in sys.argv[sys.argv.index('--shots')+1].split(','):
        a,_,b=p.partition('-');only|=set(range(int(a),int(b or a)+1))
def font(s,b=False):
    for f in('/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf'%('-Bold' if b else ''),):
        if os.path.exists(f): return ImageFont.truetype(f,s)
    return ImageFont.load_default(s)
with studio(proj) as g:
    m=g.evaluate('meta()');bad=g.evaluate('check()')+problems(proj,g.evaluate('sfxPlan()'))
    n=m['n'];print(f"{n} shots, {m['length']:.1f}s, average {m['length']/n:.2f}s per shot");print('\n'.join('  ! '+b for b in bad) or '  all checks passed')
    if '--check' in sys.argv: sys.exit(1 if any('ERROR' in b or 'no sound' in b for b in bad) else 0)
    d=f'{proj}/storyboard';shutil.rmtree(d,ignore_errors=True);os.makedirs(d)
    ims=[]
    for i in range(n):
        if only and i+1 not in only: continue
        im=Image.open(io.BytesIO(base64.b64decode(g.evaluate(f'shotStill({i})').split(',')[1])))
        ims.append((i,im.resize((560,315) if m['W']>m['H'] else (300,533),Image.LANCZOS)))
tw,th=ims[0][1].size;cols=3 if tw>th else 5;per=cols*(4 if tw>th else 2);cap=74;f1,f2=font(20,1),font(16)
for k in range(0,len(ims),per):
    part=ims[k:k+per];rows=-(-len(part)//cols);S=Image.new('RGB',(cols*(tw+18)+18,rows*(th+cap+14)+18),'#f4f2ee');D=ImageDraw.Draw(S)
    for q,(i,im) in enumerate(part):
        x=18+(q%cols)*(tw+18);y=18+(q//cols)*(th+cap+14);S.paste(im,(x,y));a,b,vo,fx=m['shots'][i]
        D.text((x,y+th+5),f'{i+1}',font=f1,fill='#2c125c');D.text((x+44,y+th+8),f'{int(a//60)}:{a%60:05.2f}  ({b-a:.1f}s)',font=f2,fill='#6b6480')
        if fx: D.text((x+(tw-D.textlength('sound: '+', '.join(fx),font=f2) if tw>400 else 0),y+th+(8 if tw>400 else 54)),'sound: '+', '.join(fx),font=f2,fill='#b3242c')
        ln='';yy=y+th+31;r=0
        for t in vo.split()+[None]:
            if t is None or D.textlength(ln+t,font=f2)>tw-4:
                if r<2: D.text((x,yy),ln if t is None or r<1 else ln.rstrip()+'…',font=f2,fill='#1f1a2e');yy+=20;r+=1
                ln=''
            if t: ln+=t+' '
    S.save(f'{d}/board_{k//per+1:02d}.jpg',quality=88);print(f'{d}/board_{k//per+1:02d}.jpg')
