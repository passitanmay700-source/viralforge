"""Local server + headless browser shared by every script. Usage from a script: with studio(project) as page: ..."""
import contextlib,functools,glob,http.server,json,os,shutil,subprocess,sys,threading
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def server(project):
    project=os.path.abspath(project)
    class H(http.server.SimpleHTTPRequestHandler):
        extensions_map={**http.server.SimpleHTTPRequestHandler.extensions_map,'.js':'text/javascript','.webp':'image/webp','.woff2':'font/woff2'}
        def translate_path(self,p):
            p=os.path.normpath(p.split('?')[0]).replace('\\','/').lstrip('/')  # Windows separator fix
            return os.path.join(project,p[8:]) if p.startswith('project/') else os.path.join(ROOT,p)
        def do_GET(self):
            if self.path.startswith('/assets.json'):
                b=json.dumps(sorted(f for f in os.listdir(ROOT+'/assets') if f.endswith('.webp'))).encode()
                self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b);return
            super().do_GET()
        def end_headers(self): self.send_header('Cache-Control','no-store');super().end_headers()
        def log_message(self,*a): pass
    s=http.server.ThreadingHTTPServer(('127.0.0.1',0),H);threading.Thread(target=s.serve_forever,daemon=True).start();return s
def chrome():
    for n in('google-chrome','google-chrome-stable','chromium','chromium-browser'):
        if shutil.which(n): return shutil.which(n)
    for g in('/opt/pw-browsers/chromium*/chrome-linux*/chrome','~/.cache/ms-playwright/chromium*/chrome-linux*/chrome','~/AppData/Local/ms-playwright/chromium*/chrome-win64/chrome.exe'):
        m=sorted(glob.glob(os.path.expanduser(g)))
        if m: return m[-1]
    return None
@contextlib.contextmanager
def studio(project):
    try: from playwright.sync_api import sync_playwright
    except ImportError:
        subprocess.run([sys.executable,'-m','pip','install','-q','--break-system-packages','playwright'],check=True)
        from playwright.sync_api import sync_playwright
    exe=chrome()
    if not exe: subprocess.run([sys.executable,'-m','playwright','install','chromium'],check=True)
    s=server(project);errs=[]
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path=exe,args=['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist','--no-sandbox'])
        g=b.new_page(viewport={'width':1280,'height':720});g.set_default_timeout(180000)
        g.on('pageerror',lambda e:errs.append(str(e)));g.on('console',lambda m:errs.append(m.text) if m.type=='error' and 'favicon' not in m.text and '404' not in m.text else None)
        g.goto(f'http://127.0.0.1:{s.server_port}/engine/index.html')
        for _ in range(600):
            if g.title()=='ready': break
            if any('Error' in e for e in errs): raise SystemExit('ENGINE ERROR\n'+'\n'.join(errs))
            g.wait_for_timeout(200)
        else: raise SystemExit('engine did not start\n'+'\n'.join(errs))
        yield g
        b.close()
    s.shutdown()
def ff(*a): subprocess.run(['ffmpeg','-v','error','-y',*map(str,a)],check=True)
