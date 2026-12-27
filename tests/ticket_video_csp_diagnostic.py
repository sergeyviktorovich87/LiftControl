from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import threading,re,pathlib
from playwright.sync_api import sync_playwright
events=[]
class H(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path.startswith('/embed'):
   p=self.path.replace('/embed','',1); b=f'<video id="v" src="{p}" controls autoplay muted></video>'.encode(); self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(b);return
  name=self.path.split('?')[0].lstrip('/')
  if name not in ('h264.mp4','hevc.mp4','vp8.webm'): self.send_error(404);return
  b=pathlib.Path(name).read_bytes();size=len(b);rg=self.headers.get('Range')
  if rg:
   m=re.fullmatch(r'bytes=(\d+)-(\d*)',rg);start=int(m[1]);end=int(m[2]) if m[2] else size-1
   b=b[start:end+1];self.send_response(206);self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
  else:self.send_response(200)
  self.send_header('Content-Length',str(len(b)));self.send_header('Content-Type','video/webm' if name.endswith('.webm') else 'video/mp4');self.send_header('Accept-Ranges','bytes');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','private, no-store')
  if '?none' not in self.path:self.send_header('Content-Security-Policy',"default-src 'none'; sandbox"+("; media-src 'self'" if '?self' in self.path else ''))
  self.end_headers();events.append((self.path,rg,len(b)))
  try:self.wfile.write(b)
  except BrokenPipeError:pass
 def log_message(self,*a):pass
s=ThreadingHTTPServer(('127.0.0.1',0),H);threading.Thread(target=s.serve_forever,daemon=True).start()
with sync_playwright() as p:
 b=p.chromium.launch(args=['--no-sandbox'])
 for codec in ('h264','hevc','vp8'):
  for embed in ('','/embed'):
   for csp in ('','?self','?none'):
    page=b.new_page(); msgs=[];page.on('console',lambda m:msgs.append(m.text))
    page.goto(f"http://127.0.0.1:{s.server_port}{embed}/{codec}.{('webm' if codec=='vp8' else 'mp4')}{csp}",wait_until='domcontentloaded',timeout=15000)
    page.wait_for_timeout(1200)
    print(codec,embed,csp,page.evaluate('''() => {let v=document.querySelector('video');return {dur:v?.duration,ready:v?.readyState,error:v?.error?.code,network:v?.networkState,canH264:v?.canPlayType('video/mp4; codecs="avc1.42E01E"'),canHEVC:v?.canPlayType('video/mp4; codecs="hvc1.1.6.L93.B0"')}}'''), msgs)
    page.close()
 b.close()
print(events)
