"""Local-only blind preference review: localhost, CSRF token, SQLite upserts."""
import argparse
import html
import json
from pathlib import Path
import random
import secrets
import sqlite3
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse


def load_items(root):
    report=json.loads((root/'ranked.json').read_text()); items=[]
    for topic in report['topics']:
        for r in topic['candidates']:
            path=Path(r['image']).resolve()
            if not path.is_relative_to(Path('storage/assets').resolve()) or not path.is_file(): continue
            items.append({'topic':topic['topic'],'title':topic.get('title'),'uid':r['uid'],'sha256':r['sha256'],'image':path})
    random.Random(42012).shuffle(items)
    return items

def init_db(path):
    db=sqlite3.connect(path)
    db.execute('CREATE TABLE IF NOT EXISTS ratings (topic INTEGER NOT NULL, sha256 TEXT NOT NULL, uid TEXT NOT NULL, decision TEXT NOT NULL CHECK(decision IN (\'like\',\'dislike\',\'skip\')), updated_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(topic,sha256))')
    db.commit(); return db

def save(db,item,decision):
    if decision not in ('like','dislike','skip'): raise ValueError('bad decision')
    db.execute('INSERT INTO ratings(topic,sha256,uid,decision) VALUES(?,?,?,?) ON CONFLICT(topic,sha256) DO UPDATE SET uid=excluded.uid,decision=excluded.decision,updated_at=CURRENT_TIMESTAMP',(item['topic'],item['sha256'],item['uid'],decision)); db.commit()

def serve(root,port):
    items=load_items(root); db=init_db(root/'ratings.sqlite3'); token=secrets.token_urlsafe(32)
    titles=['','Снегирь','Осенняя корзинка с грибами','Хэллоуин','Букет','Медвежонок на санках','Английские буквы и фигуры','Мама и ребёнок']
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def respond(self,status,data,mime):
            self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Content-Security-Policy',"default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"); self.end_headers(); self.wfile.write(data)
        def valid_host(self): return self.headers.get('Host') in (f'127.0.0.1:{port}',f'localhost:{port}')
        def do_GET(self):
            if not self.valid_host(): return self.respond(403,b'Forbidden','text/plain')
            u=urlparse(self.path); q=parse_qs(u.query)
            if u.path=='/image':
                try: idx=int(q.get('i',['-1'])[0]); assert 0<=idx<len(items); b=items[idx]['image'].read_bytes()
                except (ValueError,AssertionError,OSError): return self.respond(404,b'Not found','text/plain')
                return self.respond(200,b,'image/png' if b.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg' if b.startswith(b'\xff\xd8\xff') else 'application/octet-stream')
            if u.path!='/': return self.respond(404,b'Not found','text/plain')
            if not items: return self.respond(200,'Нет изображений для оценки'.encode(),'text/plain; charset=utf-8')
            try: idx=max(0,min(len(items)-1,int(q.get('i',['0'])[0])))
            except ValueError: idx=0
            item=items[idx]; row=db.execute('SELECT decision FROM ratings WHERE topic=? AND sha256=?',(item['topic'],item['sha256'])).fetchone()
            labels={'like':'нравится','dislike':'не нравится','skip':'пропущено'}; current=labels.get(row[0],'ещё не оценено') if row else 'ещё не оценено'
            page=f'''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Оценка иллюстраций</title><style>body{{font:18px sans-serif;max-width:680px;margin:2em auto;padding:0 1em}}img{{display:block;max-width:100%;height:330px;object-fit:contain;background:#eee}}button,a{{font-size:18px;padding:12px;display:inline-block}}.actions{{display:flex;flex-wrap:wrap;gap:8px}}</style><h1>{html.escape(item['title'] or titles[item['topic']])}</h1><p>{idx+1} / {len(items)} · {html.escape(item['uid'])}</p><img src="/image?i={idx}" alt="Иллюстрация для оценки"><p>Ваше решение: {current}</p><form method="post" action="/"><input type="hidden" name="token" value="{token}"><input type="hidden" name="i" value="{idx}"><div class="actions"><button name="decision" value="like">Нравится</button><button name="decision" value="dislike">Не нравится</button><button name="decision" value="skip">Пропустить</button></div></form><p><a href="/?i={max(0,idx-1)}">← Назад</a><a href="/?i={min(len(items)-1,idx+1)}">Далее →</a></p></html>'''
            return self.respond(200,page.encode(),'text/html; charset=utf-8')
        def do_POST(self):
            if not self.valid_host() or urlparse(self.path).path!='/': return self.respond(403,b'Forbidden','text/plain')
            origin=self.headers.get('Origin')
            if origin and origin not in (f'http://127.0.0.1:{port}',f'http://localhost:{port}'): return self.respond(403,b'Forbidden','text/plain')
            try:
                n=int(self.headers.get('Content-Length','0')); assert 0<n<=4096
                form=parse_qs(self.rfile.read(n).decode()); assert secrets.compare_digest(form.get('token',[''])[0],token)
                idx=int(form['i'][0]); assert 0<=idx<len(items); save(db,items[idx],form['decision'][0])
            except (ValueError,KeyError,IndexError,AssertionError,UnicodeError): return self.respond(400,b'Bad request','text/plain')
            self.send_response(303); self.send_header('Location',f'/?i={min(idx+1,len(items)-1)}'); self.send_header('Content-Length','0'); self.end_headers()
    print(f'Откройте http://127.0.0.1:{port}/ ; для остановки Ctrl+C',flush=True)
    try: HTTPServer(('127.0.0.1',port),Handler).serve_forever()
    finally: db.close()

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,default=Path('storage/assets/c12b')); p.add_argument('--port',type=int,default=8765); a=p.parse_args(); serve(a.root,a.port)
if __name__=='__main__': main()
