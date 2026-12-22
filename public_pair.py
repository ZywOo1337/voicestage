"""两条独立监听，公网只提供两个终端和认证后的动作回执。"""
import asyncio,base64,hashlib,io,json,os,re,secrets,time,webbrowser,sys
from pathlib import Path
from urllib.parse import urlsplit
from aiohttp import web,ClientSession,ClientTimeout,WSMsgType
import qrcode

ROOT=Path(__file__).resolve().parent
from start_best import PORT
LOCAL=f'http://127.0.0.1:{PORT}'
DASH='http://127.0.0.1:8770'
EXE=ROOT/'runs/tunnel/cloudflared.exe'
SHA='6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264'
FILES={'/show-client.js':'show-client.js','/screen.js':'screen.js','/remote.css':'remote.css','/join/phone':'screen.html','/join/pad':'screen.html'}
ROLES=('phone','pad')
HEADERS={'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff',
         'X-Frame-Options':'DENY','X-Robots-Tag':'noindex, nofollow'}
def image(url):
    buf=io.BytesIO()
    qrcode.make(url,box_size=7,border=4).save(buf,format='PNG')
    return 'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode()

class Pair:
    def __init__(self, session):
        self.session=session
        self.keys={r:secrets.token_urlsafe(24) for r in ROLES}
        self.public=''
        self.ready=False
        self.stop=asyncio.Event()
        self.open=set()
        self.active={}
        self.expires=time.time()+4*3600
        self.csrf=secrets.token_urlsafe(24)
        self.qrs={}
        self.version=int(time.time()*1000)
    async def info(self):
        async with self.session.get(LOCAL+'/api/info',allow_redirects=False) as resp:
            data=await resp.json()
            if data.get('app')!='VoiceStage':raise ValueError('主控未启动')
            return data
    def url(self,role):
        return f'{self.public}/join/{role}#{self.keys[role]}'
    async def serve(self,req):
        if req.method!='GET' or req.path not in FILES or req.query_string:
            raise web.HTTPNotFound()
        name=FILES[req.path]
        content=(ROOT/'web'/name).read_bytes()
        headers=dict(HEADERS)
        headers['Content-Security-Policy']="default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; connect-src 'self' wss://"+self.public[8:]+"; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        return web.Response(body=content,headers=headers,charset='utf-8',
                            content_type={'.js':'text/javascript','.html':'text/html','.css':'text/css'}[Path(name).suffix])
    async def bridge(self,req):
        if not self.public or req.headers.get('Origin')!=self.public or req.query_string or len(self.open)>=16:
            raise web.HTTPForbidden()
        ws=web.WebSocketResponse(heartbeat=12,max_msg_size=2048,compress=False)
        await ws.prepare(req)
        self.open.add(ws)
        role=None
        try:
            obj=await ws.receive_json(timeout=5)
            role=obj.get('role')
            if not isinstance(role,str) or role not in ROLES or not secrets.compare_digest(str(obj.get('key')),self.keys[role]):
                await ws.close(code=4003)
                return ws
            if role in self.active:
                await ws.close(code=4009)
                return ws
            self.active[role]=ws
            data=await self.info()
            token=urlsplit(data['urls'][role]).fragment
            async with self.session.ws_connect(LOCAL+'/ws',origin=LOCAL,max_msg_size=131072,heartbeat=8) as upstream:
                await upstream.send_json(dict(role=role,key=token))
                async def remote():
                    last=time.monotonic()
                    count=0
                    async for msg in ws:
                        if msg.type!=WSMsgType.TEXT:break
                        now=time.monotonic()
                        if now-last>1:
                            last=now
                            count=0
                        count+=1
                        if count>20:break
                        item=json.loads(msg.data)
                        if not isinstance(item,dict):break
                        reply={}
                        if type(item.get('sync')) is int and 0<item['sync']<2**53:
                            reply['sync']=item['sync']
                        elif type(item.get('rtt')) is int and 0<=item['rtt']<=15000:
                            reply['rtt']=item['rtt']
                        if isinstance(item.get('cue'),dict) and len(msg.data)<=768:
                            reply['cue']=item['cue']
                        if isinstance(item.get('state'),str):
                            reply['state']=item['state'][:48]
                        if isinstance(item.get('task'),str) and isinstance(item.get('text'),str):
                            reply.update(task=item['task'][:64],text=item['text'][:64],ok=item.get('ok') is True)
                        if reply:await upstream.send_json(reply)
                async def local():
                    async for msg in upstream:
                        if msg.type!=WSMsgType.TEXT:break
                        await ws.send_str(msg.data)
                jobs=[asyncio.create_task(fn()) for fn in (remote,local)]
                try:
                    await asyncio.wait(jobs,return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for job in jobs:job.cancel()
                    await asyncio.gather(*jobs,return_exceptions=True)
                if upstream.close_code in (4003,4009):await ws.close(code=upstream.close_code)
        except (ValueError,TypeError,AttributeError,TimeoutError,ConnectionError):
            await ws.close(code=4003)
        except Exception as err:
            print("配对连接断开",type(err).__name__,flush=True)
        finally:
            self.open.discard(ws)
            if isinstance(role,str) and self.active.get(role) is ws:self.active.pop(role,None)
            await ws.close()
        return ws
    async def dashboard(self,req):
        if req.remote!='127.0.0.1' or req.host!=DASH[7:] or req.headers.get('Origin',DASH)!=DASH:
            raise web.HTTPForbidden()
        if req.method=='POST':
            if not secrets.compare_digest(req.headers.get('X-Pair-Stop',''),self.csrf):
                raise web.HTTPForbidden()
            asyncio.get_running_loop().call_later(.5,self.stop.set)
            return web.json_response({'ok':True})
        if req.path=='/status':
            if req.query.get('native')=='1':
                for role in ROLES:
                    if self.ready and role not in self.qrs:self.qrs[role]=image(self.url(role))
                return web.json_response(dict(ready=self.ready,version=self.version,expires=self.expires,
                    qr=self.qrs if self.ready else {}),headers=HEADERS)
            return web.json_response(dict(online=list(self.active),ready=self.ready,version=self.version),headers=HEADERS)
        page=(ROOT/'web/pair_public.html').read_text(encoding='utf8').replace('http://127.0.0.1:8767/',LOCAL+'/')
        for role in ROLES:
            if self.ready and role not in self.qrs:self.qrs[role]=image(self.url(role))
            page=page.replace('__QR_'+role+'__',self.qrs.get(role,'data:,')).replace('__URL_'+role+'__',self.url(role) if self.ready else '')
        page=page.replace('__READY__',str(self.ready).lower())
        page=page.replace('__VERSION__',str(self.version)).replace('__STOP__',self.csrf).replace('__END__',time.strftime('%m 月 %d 日 %H:%M',time.localtime(self.expires)))
        return web.Response(text=page,content_type='text/html',headers=HEADERS)
    def apps(self):
        public=web.Application(client_max_size=2048)
        for path in FILES:public.router.add_get(path,self.serve,allow_head=False)
        public.router.add_get('/ws',self.bridge,allow_head=False)
        private=web.Application(client_max_size=1024)
        private.router.add_get('/',self.dashboard)
        private.router.add_get('/status',self.dashboard)
        private.router.add_post('/stop',self.dashboard)
        return public,private

async def run():
    if '--cloudflare' in sys.argv:
        if hashlib.sha256(EXE.read_bytes()).hexdigest()!=SHA:raise RuntimeError('请核对 cloudflared 文件')
        command=[str(EXE),'tunnel','--no-autoupdate','--protocol','http2','--url','http://127.0.0.1:8771']
    else:
        hosts=ROOT/'runs/tunnel/hosts.check'
        key=hosts.read_text(encoding='ascii').strip().split()
        if len(key)!=3 or key[:2]!=['localhost.run','ssh-ed25519'] or base64.b64encode(hashlib.sha256(base64.b64decode(key[2])).digest()).decode().rstrip('=')!='pG6qrBxubYfWa1Zadu/V0NUgjEDiBds/7e2xzte/QNM':
            raise RuntimeError('请核对中继公钥')
        command=['ssh.exe','-F','none','-n','-T','-o','UserKnownHostsFile=runs/tunnel/hosts.check',
                 '-o','StrictHostKeyChecking=yes','-o','HostKeyAlgorithms=ssh-ed25519',
                 '-o','IdentityAgent=none','-o','PubkeyAuthentication=no','-o','BatchMode=yes',
                 '-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=20','-o','ServerAliveCountMax=3',
                 '-o','ConnectTimeout=15','-R','80:127.0.0.1:8771','nokey@localhost.run']
    async with ClientSession(timeout=ClientTimeout(total=5),trust_env=False) as session:
        pair=Pair(session)
        if '--native' in sys.argv:
            import threading
            loop=asyncio.get_running_loop()
            def parent():
                sys.stdin.readline()
                if not loop.is_closed():
                    loop.call_soon_threadsafe(pair.stop.set)
            threading.Thread(target=parent,daemon=True).start()
        await pair.info()
        runners=[]
        proc=None
        tasks=[]
        try:
            for app,port in zip(pair.apps(),(8771,8770)):
                runner=web.AppRunner(app,access_log=None,shutdown_timeout=2)
                await runner.setup()
                runners.append(runner)
                await web.TCPSite(runner,'127.0.0.1',port).start()
            if '--native' not in sys.argv and not os.getenv('NO_BROWSER'):webbrowser.open(DASH)
            async def watch():
                async for msg in proc.stdout:
                    line=msg.decode(errors='replace').strip()
                    match=re.search(r'https://[a-z0-9-]+\.(?:trycloudflare\.com|(?:app\.)?lhr\.life|lhr\.rocks)(?=[\s/\x1b]|$)',line)
                    if match and match.group()!=pair.public:
                        pair.public=match.group()
                        pair.version+=1
                        pair.qrs.clear()
                        print('配对地址更新',pair.version,flush=True)
                    if ('Registered tunnel connection' in line or (match and command[0]=='ssh.exe')) and pair.public and not pair.ready:
                        pair.ready=True
                        print('已连接。配对页',DASH,flush=True)
                    if not pair.ready and re.search('failed|denied|error:|timed out|closed by|refused|failure|^ssh:',line,re.I):
                        print(line[:220],flush=True)
            async def health():
                failures=0
                async with ClientSession(timeout=ClientTimeout(total=15),trust_env=True) as external:
                    while True:
                        await asyncio.sleep(35)
                        if not pair.ready:return
                        if pair.active:
                            failures=0
                            continue
                        try:
                            async with external.get(pair.public+'/join/phone',allow_redirects=False) as res:
                                ok=res.status==200 and b'/screen.js' in await res.read()
                        except Exception:
                            ok=False
                        failures=0 if ok else failures+1
                        if failures>=3 and not pair.active:return
            delay=2
            while not pair.stop.is_set() and time.time()<pair.expires:
                proc=await asyncio.create_subprocess_exec(*command,cwd=ROOT,stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT,
                    creationflags=0x08000000 if os.name=='nt' else 0)
                tasks=[asyncio.create_task(t) for t in (watch(),pair.stop.wait(),proc.wait(),health())]
                await asyncio.wait(tasks,timeout=max(0,pair.expires-time.time()),return_when=asyncio.FIRST_COMPLETED)
                for task in tasks:task.cancel()
                await asyncio.gather(*tasks,return_exceptions=True)
                if proc.returncode is None:
                    proc.terminate()
                    await proc.wait()
                if pair.stop.is_set() or time.time()>=pair.expires:break
                delay=2 if pair.ready else min(30,delay*2)
                print(time.strftime('%H:%M:%S'),'通道已断开，准备重连',proc.returncode,flush=True)
                pair.ready=False
                pair.public=''
                pair.qrs.clear()
                pair.version+=1
                pair.keys={r:secrets.token_urlsafe(24) for r in ROLES}
                await asyncio.gather(*(ws.close() for ws in list(pair.open)),return_exceptions=True)
                try:await asyncio.wait_for(pair.stop.wait(),delay)
                except TimeoutError:pass
        finally:
            if proc and proc.returncode is None:
                proc.terminate()
                await proc.wait()
            for t in tasks:t.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            await asyncio.gather(*(ws.close() for ws in list(pair.open)),return_exceptions=True)
            for runner in runners:await runner.cleanup()
            print('公网连接已关闭。',flush=True)

if __name__=='__main__':
    try:asyncio.run(run())
    except KeyboardInterrupt:pass
