#!/usr/bin/env python3
"""thumbs.py PROJECT -> PROJECT/thumbnail_1.jpg ... from story.js `thumbs` (1280x720, or 1080x1920 for 9:16)"""
import base64,io,sys
from PIL import Image
from common import studio
P=sys.argv[1]
with studio(P) as g:
    for i in range(g.evaluate('meta()')['thumbs']):
        im=Image.open(io.BytesIO(base64.b64decode(g.evaluate(f'thumb({i})').split(',')[1])))
        if im.width>im.height: im=im.resize((1280,720),Image.LANCZOS)
        im.save(f'{P}/thumbnail_{i+1}.jpg',quality=93);print(f'{P}/thumbnail_{i+1}.jpg',im.size)
