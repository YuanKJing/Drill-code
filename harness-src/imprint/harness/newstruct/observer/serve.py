#!/usr/bin/env python3
"""Read-only, loopback operator viewer. Session files and videos never enter Git."""
import argparse
import difflib
import hashlib
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json
import mimetypes
from pathlib import Path
import threading
import time
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError


def read_json(p, default=None):
    try: return json.loads(p.read_text())
    except (OSError, ValueError): return default


def lines(p):
    try: raw=p.read_text().splitlines()
    except OSError: return []
    out=[]
    for row in raw:
        try: out.append(json.loads(row))
        except ValueError: pass
    return out


class View:
    def __init__(self, session):
        self.session=session.resolve(); self.root=self.session/'observer'
        self.root.mkdir(exist_ok=True)
        self.files={}; self.lock=threading.Lock(); self.revisions=[]; self.previous={}
        self.state={}

    def asset(self, p):
        if not p.is_file(): return None
        key=hashlib.sha256(str(p.resolve()).encode()).hexdigest()[:24]
        self.files[key]=p
        return '/asset/'+key

    def update(self):
        with self.lock:
            rolls=[]
            for p in sorted((self.root/'rollouts').glob('*/metadata.json')):
                m=read_json(p,{})
                m.update(id=p.parent.name,events=lines(p.parent/'events.jsonl'),frames_map=lines(p.parent/'frames.jsonl'),
                         video=self.asset(p.parent/'video.mp4') if m.get('status')=='complete' else None,
                         live=self.asset(p.parent/'live.jpg'))
                program=self.root/'programs'/m.get('code_hash','')
                m['code']={str(f.relative_to(program)):f.read_text(errors='replace') for f in program.rglob('*') if f.is_file()}
                rolls.append(m)
            rolls.sort(key=lambda m:m.get('started_at',0))
            native=[]
            for p in sorted((self.session/'native/results').glob('*exploration*/sim/sensors.mp4')):
                native.append({'name':p.parent.parent.name,'video':self.asset(p),'note':'RAX exploration/rehearsal; native camera recording, no practice event alignment'})
            for p in sorted((self.root/'exports').glob('*.mp4')):
                native.append({'name':p.stem,'video':self.asset(p),'note':'Operator-selected exported recording; not learner feedback'})
            memory=self.session/'agent-workspace/memory/experience'
            docs={p.name:p.read_text(errors='replace') for p in memory.glob('*.md')}
            # Track code and notebook changes while the agent works, including failed edits.
            tracked={**{'experience/'+n:t for n,t in docs.items()}}
            for p in (self.session/'agent-workspace/code').rglob('*'):
                if p.is_file() and not p.is_symlink() and p.suffix in ('.py','.json') and p.stat().st_size<200000:
                    tracked['code/'+str(p.relative_to(self.session/'agent-workspace/code'))]=p.read_text(errors='replace')
            changes=[]
            for name in sorted(set(tracked)|set(self.previous)):
                old,new=self.previous.get(name,''),tracked.get(name,'')
                if old!=new:
                    changes.append({'file':name,'diff':''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile=name+' (before)',tofile=name+' (after)'))})
            if changes:
                revision={'wall_time':time.time(),'changes':changes}
                self.revisions.append(revision)
                with (self.root/'revisions.jsonl').open('a') as f: f.write(json.dumps(revision)+'\n')
            self.previous=tracked
            self.state={'session':self.session.name,'lifecycle':read_json(self.session/'agent-lifecycle.json',{}),
                        'condition':read_json(self.session/'newstruct_condition.json',{}),'rollouts':rolls,'native':native,
                        'documents':docs,'experience':read_json(memory/'state.json',{}),'revisions':lines(self.root/'revisions.jsonl'),
                        'updated_at':time.time()}

    def watch(self):
        while True:
            try: self.update()
            except Exception as e: print(type(e).__name__,str(e),flush=True)
            time.sleep(3)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('session',type=Path);ap.add_argument('--port',type=int,default=8765);ap.add_argument('--peer-port',type=int);ap.add_argument('--archive-port',type=int);ap.add_argument('--original-port',type=int)
    a=ap.parse_args();view=View(a.session);view.update()
    threading.Thread(target=view.watch,daemon=True).start()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path=urlparse(self.path).path
            prefix = next((p for p in ('/retry', '/previous', '/original') if path.startswith(p+'/')), None)
            if prefix:
                port = {'/retry': a.peer_port, '/previous': a.archive_port, '/original': a.original_port}[prefix]
                if not port:
                    self.send_error(404, 'No parallel run configured');return
                headers={}
                if self.headers.get('Range'):headers['Range']=self.headers['Range']
                target='http://127.0.0.1:'+str(port)+self.path[len(prefix):]
                try:
                    with urlopen(Request(target,headers=headers),timeout=15) as response:
                        self.send_response(response.status)
                        for key in ('Content-Type','Content-Length','Content-Range','Accept-Ranges','Cache-Control'):
                            if response.headers.get(key):self.send_header(key,response.headers[key])
                        self.end_headers()
                        while True:
                            block=response.read(65536)
                            if not block:break
                            self.wfile.write(block)
                except HTTPError as e:self.send_error(e.code)
                except URLError:self.send_error(502,'Parallel viewer temporarily unavailable')
                return
            if path=='/':
                data=Path(__file__).with_name('index.html').read_bytes();typ='text/html; charset=utf-8'
            elif path=='/api/state':
                with view.lock: data=json.dumps(view.state,default=str).encode()
                typ='application/json'
            elif path.startswith('/asset/'):
                with view.lock: p=view.files.get(path.split('/')[-1])
                if not p or not p.is_file(): self.send_error(404);return
                size=p.stat().st_size;start,end=0,size-1;partial=False
                if self.headers.get('Range'):
                    try:
                        unit,span=self.headers['Range'].split('=',1);assert unit=='bytes'
                        left,right=span.split('-',1);start=int(left or 0);end=min(int(right) if right else end,end)
                        assert 0<=start<=end<size
                        partial=True
                    except Exception: self.send_error(416);return
                self.send_response(206 if partial else 200)
                self.send_header('Content-Type',mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
                self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1))
                if partial:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                self.end_headers()
                with p.open('rb') as f:
                    f.seek(start);remaining=end-start+1
                    while remaining:
                        block=f.read(min(65536,remaining))
                        if not block:break
                        self.wfile.write(block);remaining-=len(block)
                return
            else:self.send_error(404);return
            self.send_response(200);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
        def log_message(self,*args):pass
    print(f'Viewer: http://127.0.0.1:{a.port} session={a.session}',flush=True)
    ThreadingHTTPServer(('127.0.0.1',a.port),Handler).serve_forever()

if __name__=='__main__':main()
