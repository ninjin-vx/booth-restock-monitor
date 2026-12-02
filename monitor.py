from __future__ import annotations
import io, json, math, os, queue, re, socket, struct, sys, tempfile, threading, time, wave, webbrowser
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib import request, parse, error
import tkinter as tk
from tkinter import ttk

VERSION = '0.4.3'
DEFAULT_URL = 'https://booth.pm/ja/items/8980500'
JST = timezone(timedelta(hours=9))
ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
DATA = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'BOOTHStockMonitor'
CONFIG = DATA / 'settings.json'
VOICE_LOCK = threading.Lock()
VOICE_TEXT = {'stock':'在庫が復活したのだ。', 'failed':'監視に失敗したのだ。', 'test':'アラームのテストなのだ。'}
T = {
'JP': dict(title='BOOTH 在庫監視ツール', subtitle='1商品 / 日本標準時 / 非公式', url='商品URL', webhook='Discord Webhook URL（任意）', interval='監視間隔', volume='アラーム音量（音声共通）', start='監視スタート', stop='監視停止', discord='Discord通知テスト', alarm='アラームテスト', clock='日本標準時 (JST)', next='次回監視', last='最終監視', log='監視ログ', stopped='監視停止中', starting='時刻同期・開始準備中', running='監視中', failed='監視失敗', unknown='未確認', stock='在庫あり', out='在庫なし', sync='NICT 同期済み', syncing='NICT 同期中', unsync='NICT 未同期', invalid='BOOTHの商品URLを入力してください。', invalid_hook='有効なDiscord Webhook URLを入力してください。', ready='起動しました', begin='監視開始', end='監視停止', checked='在庫確認', notify='在庫を検出しました', discord_ok='Discord通知成功', discord_fail='Discord通知失敗', alarm_test='アラームテスト', audio_missing='ずんだもん音声未生成（アラームのみ）', audio_ready='ずんだもん音声準備済み', audio_busy='ずんだもん音声を準備中', time_fail='NICT時刻同期失敗', waiting='次の監視時刻を待機中', error='エラー', test_message='BOOTH在庫監視ツール：通知テスト', hint='購入操作は行いません。BOOTH公式の入荷通知も併用してください。', sec='秒', product='監視対象'),
'EN': dict(title='BOOTH Restock Monitor', subtitle='Single item / Japan Standard Time / Unofficial', url='Product URL', webhook='Discord webhook URL (optional)', interval='Check interval', volume='Alarm & voice volume', start='Start monitoring', stop='Stop monitoring', discord='Test Discord', alarm='Test alarm', clock='Japan Standard Time (JST)', next='Next check', last='Last check', log='Activity log', stopped='Stopped', starting='Synchronizing / starting', running='Monitoring', failed='Monitoring failed', unknown='Unknown', stock='In stock', out='Out of stock', sync='NICT synchronized', syncing='Synchronizing with NICT', unsync='NICT not synchronized', invalid='Enter a valid BOOTH item URL.', invalid_hook='Enter a valid Discord webhook URL.', ready='Application started', begin='Monitoring started', end='Monitoring stopped', checked='Stock checked', notify='Stock detected', discord_ok='Discord notification sent', discord_fail='Discord notification failed', alarm_test='Alarm test', audio_missing='Zundamon voice not prepared (alarm only)', audio_ready='Zundamon voice ready', audio_busy='Preparing Zundamon voice', time_fail='NICT time synchronization failed', waiting='Waiting for scheduled check', error='Error', test_message='BOOTH Restock Monitor: notification test', hint='No automatic purchases. Also use BOOTH’s official restock notifications.', sec='s', product='Product')}

T['JP'].update(quarter='15分ごと', open_page='商品ページを開く', auto_open='在庫復活時に商品ページを自動で開く', opened='商品ページを開きました', open_failed='商品ページを開けませんでした')
T['EN'].update(quarter='15 min', open_page='Open product page', auto_open='Open product page automatically when in stock', opened='Product page opened', open_failed='Could not open product page')
T['JP'].update(retrying='監視失敗・自動再開待ち', resumed='監視を自動再開')
T['EN'].update(retrying='Monitoring failed — retry pending', resumed='Monitoring resumed automatically')
INTERVALS = (30,45,60,900)
RETRY_SECONDS = 30

class MonitorError(Exception):
    def __init__(self, message, retry_after=0):
        super().__init__(message)
        self.retry_after=retry_after

def item_url(value):
    u = parse.urlsplit(value.strip())
    host = u.hostname or ''
    if u.scheme != 'https' or not (host == 'booth.pm' or host.endswith('.booth.pm')) or u.username or u.password or u.port not in (None,443):
        raise ValueError('BOOTH URL')
    m = re.fullmatch(r'/(?:[a-z]{2}(?:-[a-zA-Z]{2})?/)?items/(\d+)/?', u.path)
    if not m: raise ValueError('BOOTH item URL')
    # Always request Japanese UI for consistent parsing, no query tracking parameters.
    return f'https://booth.pm/ja/items/{m.group(1)}'

def webhook_url(value):
    u = parse.urlsplit(value.strip())
    if u.scheme != 'https' or u.netloc != 'discord.com' or not re.fullmatch(r'/api(?:/v\d+)?/webhooks/\d+/[\w-]+',u.path) or u.query or u.fragment:
        raise ValueError('Discord webhook URL')
    return value.strip()

class SafeRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old,new=parse.urlsplit(req.full_url),parse.urlsplit(newurl)
        if old.hostname == 'discord.com' or old.hostname == '127.0.0.1': raise MonitorError('Unexpected redirect')
        if new.scheme != 'https' or not (new.hostname == 'booth.pm' or (new.hostname or '').endswith('.booth.pm')) or not re.search(r'/items/\d+/?$',new.path): raise MonitorError('Unexpected redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
OPENER=request.build_opener(SafeRedirect())
LOCAL=request.build_opener(request.ProxyHandler({}),SafeRedirect())

def fetch(url, data=None, headers=None, timeout=10, limit=4_000_000, local=False):
    h={'User-Agent':'BOOTHRestockMonitor/0.4 (unofficial stock notification tool)', 'Accept-Language':'ja'}
    h.update(headers or {})
    req=request.Request(url,data=data,headers=h)
    try:
        with (LOCAL if local else OPENER).open(req,timeout=timeout) as res:
            b=res.read(limit+1)
            if len(b)>limit: raise MonitorError('Response too large')
            return b
    except error.HTTPError as e:
        # Never print URLs (webhook contains a secret).
        retry_after=0
        value=e.headers.get('Retry-After','') if e.headers else ''
        try:
            retry_after=max(0,int(value))
        except ValueError:
            try:
                from email.utils import parsedate_to_datetime
                retry_after=max(0,math.ceil(parsedate_to_datetime(value).timestamp()-time.time()))
            except (ValueError,TypeError,OverflowError): pass
        if e.code==429: retry_after=max(retry_after,60)
        raise MonitorError(f'HTTP {e.code}',retry_after) from None
    except (OSError,error.URLError): raise MonitorError('Network connection failed') from None

# Lightweight HTML tree. Inspect actual controls, never the entire document's text.
class Node:
    def __init__(self,tag='',attrs=(),parent=None):
        self.tag=tag; self.attrs=dict(attrs); self.parent=parent; self.children=[]
    def text(self):
        if self.tag in ('script','style','template'): return ''
        return ''.join(c.text() if isinstance(c,Node) else c for c in self.children)
    def walk(self):
        yield self
        for c in self.children:
            if isinstance(c,Node): yield from c.walk()
    def lineage(self):
        n=self
        while n is not None: yield n; n=n.parent
    def desc(self): return ' '.join(str(self.attrs.get(k,'')) for k in ('class','id','data-testid','data-component')).lower()

class Tree(HTMLParser):
    VOID=set('area base br col embed hr img input link meta param source track wbr'.split())
    def __init__(self): super().__init__(convert_charrefs=True); self.root=Node(); self.cur=self.root
    def handle_starttag(self,tag,attrs):
        n=Node(tag,attrs,self.cur); self.cur.children.append(n)
        if tag not in self.VOID: self.cur=n
    def handle_startendtag(self,tag,attrs):
        self.cur.children.append(Node(tag,attrs,self.cur))
    def handle_endtag(self,tag):
        n=self.cur
        while n.parent is not None:
            if n.tag==tag: self.cur=n.parent; return
            n=n.parent
    def handle_data(self,data): self.cur.children.append(data)

def classify_html(html):
    tree=Tree(); tree.feed(html); nodes=list(tree.root.walk())
    title=next((n.attrs.get('content','') for n in nodes if n.tag=='meta' and n.attrs.get('property')=='og:title'), '')
    if not title: title=next((n.text().strip() for n in nodes if n.tag=='h1'), '')
    if not title: raise MonitorError('Product title not found')
    title=re.sub(r'\s+-\s+[^-]*\s+-\s+BOOTH\s*$','',title).strip()
    excluded=re.compile(r'(?:recommend|related|item-description|item_description|shop-items|footer|description-area|other-items|similar-items|item-card|item_card)')
    def eligible(n):
        return not any(a.tag in ('footer','nav','aside','template') or excluded.search(a.desc()) or 'hidden' in a.attrs or a.attrs.get('aria-hidden')=='true' or 'display:none' in a.attrs.get('style','').replace(' ','') for a in n.lineage())
    # Prefer BOOTH item variation controls. Otherwise only consider exact controls
    # before the first description/recommendation block (never related item cards).
    scoped=[n for n in nodes if eligible(n) and re.search(r'(?:item[-_]variation|variation[-_](?:cart|list|item|container)|purchase[-_]area)',n.desc())]
    if scoped:
        ids={id(x) for n in scoped for x in n.walk()}; candidates=[n for n in nodes if id(n) in ids]
    else:
        candidates=[]
        for n in nodes:
            if excluded.search(n.desc()) and re.search(r'(?:description|recommend|related|other-items|similar-items)',n.desc()): break
            candidates.append(n)
    yes=no=False
    for n in candidates:
        if not eligible(n): continue
        if n.tag not in ('button','a','input') and n.attrs.get('role')!='button': continue
        txt=' '.join((n.attrs.get('value','') if n.tag=='input' else n.text()).split()).strip()
        txt=txt or n.attrs.get('aria-label','')
        if txt=='カートに入れる' and 'disabled' not in n.attrs and n.attrs.get('aria-disabled')!='true' and 'disabled' not in n.desc(): yes=True
        if txt in ('入荷お知らせメールを受け取る','入荷お知らせメールを解除する'): no=True
    if yes: return title, 'stock'
    if no: return title, 'out'
    raise MonitorError('Stock status not recognized; check product page manually')

def check_stock(url):
    html=fetch(url,headers={'Accept':'text/html','Cache-Control':'no-cache'}).decode('utf-8',errors='replace')
    return classify_html(html)

def ntp_sync():
    epoch=2208988800
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        s.settimeout(4); s.connect(('ntp.nict.jp',123))
        pkt=bytearray(48); pkt[0]=0x23
        t1=time.time(); stamp=t1+epoch; sec=int(stamp); frac=int((stamp-sec)*2**32)
        struct.pack_into('!II',pkt,40,sec,frac); s.send(pkt); data=s.recv(512); t4=time.time(); mono=time.monotonic()
    if len(data)<48 or data[0]>>6==3 or data[0]&7!=4 or not 1<=data[1]<=15 or data[24:32]!=pkt[40:48]: raise MonitorError('Invalid NTP response')
    def ts(i):
        a,b=struct.unpack_from('!II',data,i); return a-epoch+b/2**32
    t2,t3=ts(32),ts(40); delay=(t4-t1)-(t3-t2)
    if not -0.05<=delay<=2 or t3<t2: raise MonitorError('NTP delay too high')
    return (t4+(t2-t1+t3-t4)/2,mono)

def next_slot(now,interval):
    if interval not in (5,*INTERVALS): raise ValueError('Invalid interval')
    return (math.floor(now/interval)+1)*interval

def effective_interval(status, interval):
    return 5 if status == 'stock' else interval

def scheduled_check(now, last_slot, status, interval):
    # Align to JST grid, with no catch-up bursts on interval changes.
    earliest = max(now, last_slot + 5 - .001) if last_slot is not None else now
    return next_slot(earliest, effective_interval(status, interval))

def jst(ts): return datetime.fromtimestamp(ts,JST).strftime('%H:%M:%S')

def send_discord(url,message):
    fetch(webhook_url(url),json.dumps({'content':message[:1900], 'allowed_mentions':{'parse':[]}},ensure_ascii=False).encode(),{'Content-Type':'application/json'},limit=100_000)

def voice_file(kind):
    bundled=ROOT/'assets'/f'{kind}.wav'
    return bundled if bundled.exists() else DATA/'voices'/f'{kind}.wav'

def prepare_voice():
    with VOICE_LOCK:
        _prepare_voice()

def _prepare_voice():
    for kind,text in VOICE_TEXT.items():
        target=voice_file(kind)
        if target.exists(): continue
        params=parse.urlencode({'speaker':3,'text':text})
        query=fetch('http://127.0.0.1:50021/audio_query?'+params,b'',timeout=12,local=True)
        audio=fetch('http://127.0.0.1:50021/synthesis?speaker=3',query,{'Content-Type':'application/json'},timeout=30,limit=8_000_000,local=True)
        with wave.open(io.BytesIO(audio),'rb') as w:
            if w.getsampwidth()!=2: raise MonitorError('Unsupported voice WAV')
        target.parent.mkdir(parents=True,exist_ok=True); tmp=target.with_suffix('.tmp'); tmp.write_bytes(audio); tmp.replace(target)

def sound_bytes(kind,volume):
    from array import array
    rate=24000; voice_samples=[]
    voice=voice_file(kind)
    if voice.exists():
        with wave.open(str(voice),'rb') as w:
            if w.getsampwidth()==2:
                frames=array('h',w.readframes(w.getnframes())); channels=w.getnchannels(); source=w.getframerate()
                if sys.byteorder!='little': frames.byteswap()
                n=len(frames)//channels
                for i in range(int(n*rate/source)):
                    k=min(n-1,int(i*source/rate))*channels
                    voice_samples.append(sum(frames[k:k+channels])/channels)
    # Mix the electronic alarm and voice into one WAV, rather than starting
    # two Windows sound streams (which could interrupt one another).
    tone=array('h')
    for f,dur in [(880,.16),(0,.07),(1175,.22),(0,.16)]:
        for i in range(int(rate*dur)):
            env=max(0,min(1,i/(rate*.01),(rate*dur-i)/(rate*.015)))
            tone.append(int(9000*env*math.sin(2*math.pi*f*i/rate)))
    offset=int(rate*.08)
    end=max(len(tone),offset+len(voice_samples))
    n=max(end+int(rate*.35),int(rate*2.6) if kind=='stock' else 0)
    samples=array('h')
    for i in range(n):
        v=voice_samples[i-offset] if 0<=i-offset<len(voice_samples) else 0
        t=tone[i] if i<len(tone) else 0
        samples.append(max(-32768,min(32767,int((.80*v+t)*volume/100))))
    if sys.byteorder!='little': samples.byteswap()
    buf=io.BytesIO()
    with wave.open(buf,'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(samples.tobytes())
    return buf.getvalue()

class AudioPlayer:
    """Single playback channel, controlled from the Tk main thread."""
    def __init__(self, root, report):
        self.root=root; self.report=report; self.kind=None; self.job=None
        self.temp=tempfile.TemporaryDirectory(prefix='booth-monitor-audio-')
        self.path=Path(self.temp.name)/'alarm.wav'
    def stop(self):
        if self.job is not None:
            self.root.after_cancel(self.job); self.job=None
        if sys.platform=='win32' and self.kind is not None:
            import winsound
            try: winsound.PlaySound(None,0)
            except RuntimeError: self.report('Audio stop failed')
        self.kind=None
    def play(self,kind,volume):
        self.stop(); self.kind=kind
        try:
            audio=sound_bytes(kind,volume)
            with wave.open(io.BytesIO(audio),'rb') as w: duration=math.ceil(1000*w.getnframes()/w.getframerate())
            if volume>0:
                if sys.platform=='win32':
                    import winsound
                    self.path.write_bytes(audio)
                    flags=winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT
                    if kind=='stock': flags|=winsound.SND_LOOP
                    winsound.PlaySound(str(self.path),flags)
                else: self.root.bell()
            if kind!='stock': self.job=self.root.after(duration,self.finish)
            elif sys.platform!='win32' and volume>0:
                self.job=self.root.after(duration,lambda:self.play(kind,volume))
        except Exception:
            self.stop(); self.report('Audio playback failed')
    def finish(self):
        self.job=None; self.stop()
    def close(self):
        self.stop()
        try: self.temp.cleanup()
        except OSError: pass

class App:
    BG='#101722'; PANEL='#192331'; TEXT='#e8eef7'; MUTED='#a1afc0'; ACCENT='#58d0bd'
    def __init__(self,root):
        self.root=root; self.events=queue.Queue(); self.stop_event=None; self.runid=0; self.state='stopped'; self.stock='unknown'; self.product='—'; self.clock_anchor=None; self.next=None; self.last=None; self.log_rows=[]; self.request_not_before=0.0; self.worker=None; self.voice_state='audio_missing'; self.sync_state='unsync'; self.discord_busy=False; self.config_job=None
        try: cfg=json.loads(CONFIG.read_text(encoding='utf-8'))
        except Exception: cfg={}
        self.lang=tk.StringVar(value=cfg.get('lang','JP') if cfg.get('lang') in ('EN','JP') else 'JP'); self.url=tk.StringVar(value=cfg.get('url',DEFAULT_URL)); self.hook=tk.StringVar(value=cfg.get('webhook','')); self.interval=tk.IntVar(value=cfg.get('interval',60) if cfg.get('interval') in INTERVALS else 60); self.volume=tk.IntVar(value=max(0,min(100,int(cfg.get('volume',70)))))
        self.auto_open=tk.BooleanVar(value=cfg.get('auto_open',False) is True)
        self.labels={}; self.root.configure(bg=self.BG); self.root.geometry('720x820'); self.root.minsize(680,780); self.root.protocol('WM_DELETE_WINDOW',self.close)
        self.build(); self.audio=AudioPlayer(self.root,lambda detail:self.addlog('error',detail)); self.refresh(); self.addlog('ready'); self.root.after(80,self.pump); self.root.after(100,self.tick)
        for v in (self.lang,self.url,self.hook,self.interval,self.auto_open): v.trace_add('write',self.changed)
        self.volume.trace_add('write',self.volume_changed)
        threading.Thread(target=self.voice_worker,daemon=True).start()
    def t(self,key): return T[self.lang.get()].get(key,key)
    def now(self): return self.clock_anchor[0]+time.monotonic()-self.clock_anchor[1] if self.clock_anchor else time.time()
    def label(self,parent,key,**kwargs):
        w=tk.Label(parent,text=self.t(key),bg=kwargs.pop('bg',self.BG),fg=kwargs.pop('fg',self.TEXT),font=kwargs.pop('font',('Segoe UI',10)),**kwargs); self.labels[key]=w; return w
    def build(self):
        r=self.root; outer=tk.Frame(r,bg=self.BG); outer.pack(fill='both',expand=True,padx=22,pady=16)
        header=tk.Frame(outer,bg=self.BG); header.pack(fill='x'); self.label(header,'title',font=('Segoe UI',21,'bold')).pack(side='left');
        for lang in ('JP','EN'): tk.Radiobutton(header,text=lang,variable=self.lang,value=lang,indicatoron=False,width=4,bg=self.PANEL,fg=self.TEXT,selectcolor='#315b65',activebackground=self.PANEL,activeforeground=self.TEXT,relief='flat').pack(side='right',padx=2)
        self.label(outer,'subtitle',fg=self.MUTED).pack(anchor='w')
        self.credit_label=tk.Label(outer,text='VOICEVOX:ずんだもん',bg=self.BG,fg=self.TEXT,font=('Segoe UI',10)); self.credit_label.pack(anchor='w',pady=(0,10))
        panel=tk.Frame(outer,bg=self.PANEL,padx=15,pady=10); panel.pack(fill='x'); self.label(panel,'clock',bg=self.PANEL,fg=self.MUTED).pack(); self.clock_label=tk.Label(panel,bg=self.PANEL,fg=self.TEXT,font=('Consolas',32,'bold')); self.clock_label.pack(); self.sync_label=tk.Label(panel,bg=self.PANEL,fg=self.MUTED,font=('Segoe UI',9)); self.sync_label.pack(); self.state_label=tk.Label(panel,bg=self.PANEL,fg=self.ACCENT,font=('Segoe UI',17,'bold')); self.state_label.pack(pady=(6,0)); self.product_label=tk.Label(panel,bg=self.PANEL,fg=self.MUTED,wraplength=550,font=('Segoe UI',10)); self.product_label.pack(); self.stock_label=tk.Label(panel,bg=self.PANEL,fg=self.TEXT,font=('Segoe UI',12,'bold')); self.stock_label.pack(); self.times=tk.Label(panel,bg=self.PANEL,fg=self.MUTED,font=('Segoe UI',10)); self.times.pack(pady=(5,0))
        self.label(outer,'url',fg=self.MUTED).pack(anchor='w',pady=(11,2)); urlrow=tk.Frame(outer,bg=self.BG); urlrow.pack(fill='x'); self.url_entry=tk.Entry(urlrow,textvariable=self.url,bg=self.PANEL,fg=self.TEXT,insertbackground=self.TEXT,relief='flat',font=('Segoe UI',10)); self.url_entry.pack(side='left',fill='x',expand=True,ipady=6)
        self.open_button=tk.Button(urlrow,text=self.t('open_page'),command=self.open_page,bg=self.PANEL,fg=self.TEXT,activebackground='#3e8e86',activeforeground=self.TEXT,relief='flat',padx=8,pady=5); self.open_button.pack(side='right',padx=(6,0))
        self.auto_check=tk.Checkbutton(outer,text=self.t('auto_open'),variable=self.auto_open,bg=self.BG,fg=self.TEXT,selectcolor=self.PANEL,activebackground=self.BG,activeforeground=self.TEXT,highlightthickness=0); self.auto_check.pack(anchor='w',pady=(4,0))
        self.label(outer,'webhook',fg=self.MUTED).pack(anchor='w',pady=(8,2)); self.hook_entry=tk.Entry(outer,textvariable=self.hook,show='•',bg=self.PANEL,fg=self.TEXT,insertbackground=self.TEXT,relief='flat',font=('Segoe UI',10)); self.hook_entry.pack(fill='x',ipady=6)
        row=tk.Frame(outer,bg=self.BG); row.pack(fill='x',pady=(10,2)); self.label(row,'interval',fg=self.MUTED).pack(side='left'); self.radios=[]
        for n in (900,60,45,30):
            b=tk.Radiobutton(row,variable=self.interval,value=n,indicatoron=False,width=11 if n==900 else 7,bg=self.PANEL,fg=self.TEXT,selectcolor='#315b65',activebackground=self.PANEL,activeforeground=self.TEXT,relief='flat'); b.pack(side='right',padx=2); self.radios.append((n,b))
        row=tk.Frame(outer,bg=self.BG); row.pack(fill='x',pady=(8,0)); self.label(row,'volume',fg=self.MUTED).pack(side='left'); self.vol_label=tk.Label(row,bg=self.BG,fg=self.TEXT); self.vol_label.pack(side='right'); tk.Scale(outer,from_=0,to=100,orient='horizontal',variable=self.volume,showvalue=False,bg=self.BG,fg=self.TEXT,troughcolor='#344356',highlightthickness=0,activebackground=self.ACCENT).pack(fill='x')
        buttons=tk.Frame(outer,bg=self.BG); buttons.pack(fill='x',pady=(8,8)); buttons.columnconfigure((0,1),weight=1); self.buttons={}
        for i,(key,cmd) in enumerate([('start',self.start),('stop',self.stop),('discord',self.discord_test),('alarm',self.alarm_test)]):
            b=tk.Button(buttons,command=cmd,bg=self.ACCENT if key=='start' else self.PANEL,fg=self.BG if key=='start' else self.TEXT,activebackground='#3e8e86',activeforeground=self.TEXT,disabledforeground='#758498',relief='flat',font=('Segoe UI',11,'bold' if key=='start' else 'normal'),pady=8); b.grid(row=i//2,column=i%2,sticky='ew',padx=3,pady=3); self.buttons[key]=b
        self.label(outer,'log',fg=self.MUTED).pack(anchor='w'); lf=tk.Frame(outer,bg=self.PANEL); lf.pack(fill='both',expand=True,pady=(4,6)); self.log=tk.Text(lf,height=4,bg=self.PANEL,fg=self.TEXT,relief='flat',font=('Consolas',9),wrap='word',state='disabled'); self.log.pack(side='left',fill='both',expand=True,padx=7,pady=4); sb=ttk.Scrollbar(lf,command=self.log.yview); sb.pack(side='right',fill='y'); self.log.configure(yscrollcommand=sb.set)
        self.voice_label=tk.Label(outer,bg=self.BG,fg=self.MUTED,font=('Segoe UI',9)); self.voice_label.pack(); self.label(outer,'hint',fg=self.MUTED,font=('Segoe UI',9),wraplength=570).pack()
    def changed(self,*_):
        self.refresh();
        if self.config_job: self.root.after_cancel(self.config_job)
        self.config_job=self.root.after(350,self.save)
    def volume_changed(self,*_):
        self.changed()
        if self.audio.kind=='stock': self.audio.play('stock',self.volume.get())
    def save(self):
        self.config_job=None
        try:
            DATA.mkdir(parents=True,exist_ok=True); tmp=CONFIG.with_suffix('.tmp'); tmp.write_text(json.dumps(dict(lang=self.lang.get(),url=self.url.get(),webhook=self.hook.get(),interval=self.interval.get(),volume=self.volume.get(),auto_open=self.auto_open.get()),ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(CONFIG)
        except OSError: pass
    def addlog(self,key,detail=''):
        self.log_rows.append((jst(self.now()),key,detail)); self.log_rows=self.log_rows[-150:]; self.render_log()
    def render_log(self):
        self.log.config(state='normal'); self.log.delete('1.0','end'); self.log.insert('end',''.join(f'{stamp}  {self.t(key)}'+(f'  {self.t(detail)}' if detail else '')+'\n' for stamp,key,detail in self.log_rows)); self.log.config(state='disabled'); self.log.see('end')
    def refresh(self):
        self.root.title(self.t('title')+'  v'+VERSION)
        for key,w in self.labels.items(): w.config(text=self.t(key))
        for key,w in self.buttons.items(): w.config(text=self.t(key))
        for n,b in self.radios: b.config(text=self.t("quarter") if n==900 else f'{n} {self.t("sec")}')
        self.open_button.config(text=self.t("open_page")); self.auto_check.config(text=self.t("auto_open"))
        self.vol_label.config(text=f'{self.volume.get()}%'); self.voice_label.config(text=self.t(self.voice_state)); self.sync_label.config(text=self.t(self.sync_state)); self.state_label.config(text=self.t(self.state),fg='#ff9494' if self.state in ('failed','retrying') else self.ACCENT if self.state=='running' else self.MUTED); self.stock_label.config(text=self.t(self.stock)+('  /  5 '+self.t('sec') if self.stock=='stock' and self.state=='running' else ''),fg=self.ACCENT if self.stock=='stock' else self.MUTED); self.product_label.config(text=self.product)
        active=self.state in ('starting','running','retrying'); busy=self.worker is not None and self.worker.is_alive()
        self.buttons['start'].config(state='disabled' if active or busy else 'normal'); self.buttons['stop'].config(state='normal' if active else 'disabled'); self.buttons['discord'].config(state='disabled' if self.discord_busy else 'normal'); self.buttons['alarm'].config(state='disabled' if self.audio.kind=='stock' else 'normal');
        for w in [self.url_entry,self.hook_entry]+[b for n,b in self.radios]: w.config(state='disabled' if active else 'normal')
        self.render_log()
    def tick(self):
        self.clock_label.config(text=jst(self.now())); self.times.config(text=f'{self.t("next")}  {jst(self.next) if self.next else "--:--:--"}     {self.t("last")}  {jst(self.last) if self.last else "--:--:--"}')
        if self.state not in ('starting','running','retrying') and not (self.worker and self.worker.is_alive()):
            self.buttons['start'].config(state='normal',text=self.t('start'))
        self.root.after(100,self.tick)
    def emit(self,rid,kind,*args): self.events.put((rid,kind,args))
    def start(self):
        if self.state in ('starting','running','retrying') or (self.worker and self.worker.is_alive()): return
        try: url=item_url(self.url.get())
        except ValueError: self.addlog('invalid'); return
        try: hook=webhook_url(self.hook.get()) if self.hook.get().strip() else ''
        except ValueError: self.addlog('invalid_hook'); return
        self.audio.stop(); self.save(); self.runid+=1; rid=self.runid; self.stop_event=threading.Event(); self.state='starting'; self.stock='unknown'; self.product='—'; self.last=None; self.next=None; self.sync_state='syncing'; self.refresh(); self.addlog('begin'); self.worker=threading.Thread(target=self.monitor,args=(rid,self.stop_event,url,hook,self.interval.get()),daemon=True); self.worker.start()
    def stop(self):
        if self.stop_event: self.stop_event.set()
        self.audio.stop(); self.runid+=1; self.state='stopped'; self.next=None; self.sync_state='sync' if self.clock_anchor else 'unsync'; self.addlog('end'); self.refresh()
    def monitor(self,rid,stop,url,hook,interval):
        anchor=None; last_sync=0; prev='unknown'; last_slot=None; retry=False; failure_episode=False
        while not stop.is_set():
            try:
                if anchor is None or time.monotonic()-last_sync>=3600:
                    anchor=ntp_sync(); self.emit(rid,'anchor',anchor); last_sync=time.monotonic()
                now=lambda: anchor[0]+time.monotonic()-anchor[1]
                if retry:
                    # Retry immediately after the cooldown, then return to JST slots.
                    slot=now(); retry=False
                else:
                    earliest=now()+max(0,self.request_not_before-time.monotonic()) if last_slot is None else now()
                    slot=scheduled_check(earliest,last_slot,prev,interval); self.emit(rid,'next',slot)
                    if stop.wait(max(0,slot-now())): return
                    if now()-slot>1: continue
                if stop.is_set(): return
                # Keep the minimum send spacing across manual stop/start.
                self.request_not_before=time.monotonic()+5
                last_slot=slot; self.emit(rid,'checking',now())
                title,status=check_stock(url)
                if stop.is_set(): return
                self.emit(rid,'result',title,status)
                failure_episode=False
                if status=='stock' and prev!='stock':
                    self.emit(rid,'notify')
                    if hook:
                        threading.Thread(target=self.notify_discord,args=(rid,stop,hook,title,url),daemon=True).start()
                prev=status
            except Exception as e:
                delay=max(RETRY_SECONDS,getattr(e,'retry_after',0))
                self.request_not_before=max(self.request_not_before,time.monotonic()+delay)
                if stop.is_set(): return
                # Preserve last confirmed stock state to avoid duplicate restock notifications.
                # Open the browser once per consecutive failure episode, not every retry.
                now_ts=anchor[0]+time.monotonic()-anchor[1] if anchor else time.time()
                self.emit(rid,'failure',str(e) if isinstance(e,MonitorError) else 'Network or time synchronization error',now_ts+delay,not failure_episode)
                failure_episode=True
                if stop.wait(delay): return
                self.emit(rid,'resumed'); retry=True
    def notify_discord(self,rid,stop,hook,title,url):
        if stop.is_set(): return
        try: send_discord(hook,f'BOOTH: 在庫あり / In stock\n{title}\n{url}'); self.emit(rid,'log','discord_ok')
        except Exception as e: self.emit(rid,'log','discord_fail',str(e) if isinstance(e,MonitorError) else 'Network error')
    def voice_worker(self):
        if all(voice_file(k).exists() for k in VOICE_TEXT): self.emit(None,'voice','audio_ready'); return
        self.emit(None,'voice','audio_busy')
        try: prepare_voice(); self.emit(None,'voice','audio_ready')
        except Exception: self.emit(None,'voice','audio_missing')
    def open_page(self):
        try: url=item_url(self.url.get())
        except ValueError: self.addlog('invalid'); return
        def job():
            try:
                opened=webbrowser.open(url,new=2)
                self.emit(None,'log','opened' if opened else 'open_failed')
            except Exception: self.emit(None,'log','open_failed')
        threading.Thread(target=job,daemon=True).start()
    def alarm_test(self):
        if self.audio.kind=='stock': return
        self.addlog('alarm_test'); self.audio.play('test',self.volume.get()); self.refresh()
    def discord_test(self):
        try: hook=webhook_url(self.hook.get())
        except ValueError: self.addlog('invalid_hook'); return
        message=self.t('test_message'); self.discord_busy=True; self.refresh()
        def job():
            try: send_discord(hook,message); self.emit(None,'log','discord_ok')
            except Exception as e: self.emit(None,'log','discord_fail',str(e) if isinstance(e,MonitorError) else 'Network error')
            finally: self.emit(None,'discord_done')
        threading.Thread(target=job,daemon=True).start()
    def pump(self):
        while True:
            try: rid,kind,a=self.events.get_nowait()
            except queue.Empty: break
            if rid is not None and rid!=self.runid: continue
            if kind=='anchor': self.clock_anchor=a[0]; self.sync_state='sync'; self.state='running'
            elif kind=='next': self.next=a[0]
            elif kind=='checking': self.last=a[0]
            elif kind=='result':
                self.state='running'; self.product,self.stock=a; self.addlog('checked',self.stock)
                if self.stock=='stock' and self.audio.kind!='stock': self.audio.play('stock',self.volume.get())
                elif self.stock=='out' and self.audio.kind=='stock': self.audio.stop()
            elif kind=='notify':
                self.addlog('notify')
                if self.auto_open.get(): self.open_page()
            elif kind=='failure':
                if self.state=='starting' or 'NTP' in a[0] or 'time synchronization' in a[0]: self.sync_state='unsync'
                self.state='retrying'; self.stock='unknown'; self.next=a[1]; self.addlog('failed',a[0]); self.audio.play('failed',self.volume.get())
                if a[2]: self.open_page()
            elif kind=='resumed':
                self.state='running'; self.next=None; self.addlog('resumed')
            elif kind=='log': self.addlog(*a)
            elif kind=='voice': self.voice_state=a[0]
            elif kind=='discord_done': self.discord_busy=False
            elif kind=='bell': self.root.bell()
            self.refresh()
        self.root.after(80,self.pump)
    def close(self):
        if self.stop_event: self.stop_event.set()
        self.audio.close(); self.save(); self.root.destroy()

if __name__=='__main__':
    if '--prepare-voice' in sys.argv:
        prepare_voice(); print('VOICEVOX:ずんだもん — voices ready')
    else:
        root=tk.Tk(); app=App(root); root.mainloop()
