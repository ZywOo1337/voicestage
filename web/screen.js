'use strict'
// 所有计算都在终端本地完成。只有配对、回执和简短状态通过网络传输。
const $ = id => document.getElementById(id)
const practiceRole = window.frameElement?.dataset?.practice
const role = practiceRole || location.pathname.split('/').pop()
const pad = role === 'pad'
const key = practiceRole ? '' : location.hash.slice(1)
const two = n => String(n).padStart(2,'0')
const titles = ['声音的旅程','时域波形','频谱分析','语音识别','语音合成','课堂小结']
const clock = sec => two(Math.floor(sec/60))+':'+two(sec%60)
const duration = sec => (sec>=60?Math.floor(sec/60)+'分':'')+(sec%60||!sec?sec%60+'秒':'钟')
const main = $('content')
document.body.className = role
$('role').textContent = pad?'数字语音处理':'展示计时'
document.title = $('role').textContent+' · 声台'

// 刷新后沿用同一标签页的状态。计时器存结束时刻，避免后台降频造成的漂移。
const storageKey = 'lesson-'+role
let deck = {page:-1,rest:false,freq:400,answers:{}}
let timer = {limit:180,leftMs:180000,end:0,mode:'idle',span:180}
try {
  const saved = JSON.parse(sessionStorage.getItem(storageKey))
  if (!practiceRole && saved?.token===key && Number.isFinite(saved.timer?.leftMs)) {
    deck={...deck,...saved.deck}
    timer=saved.timer
  }
} catch {}
function save(){
  if(practiceRole)return
  try {sessionStorage.setItem(storageKey,JSON.stringify({token:key,deck,timer}))}catch{}
}
function remainingMs(){
  if(!timer.end)return timer.leftMs
  const ms=Math.max(0,timer.end-Date.now())
  if(ms===0){timer.leftMs=timer.end=0;timer.mode='done';save()}
  return ms
}
const seconds=()=>Math.ceil(remainingMs()/1000)
function phoneAction(action){
  const t=timer, ms=remainingMs(), n=Math.ceil(ms/1000)
  let text=''
  if(['one','three','five'].includes(action)){
    t.limit={one:60,three:180,five:300}[action]
    t.end=0; t.leftMs=t.limit*1000; t.span=t.limit; t.mode='idle'; text='已设为'+duration(t.limit)
  }else if(action==='start'||action==='begin'){
    t.span=t.limit; t.end=Date.now()+t.limit*1000; t.mode='running'; text='开始计时'
  }else if(action==='pause'||action==='break'){
    if(!n)return {ok:false,text:'计时已结束'}
    t.leftMs=ms; t.end=0; t.mode='paused'; text='已暂停'
  }else if(action==='resume'||action==='return'){
    if(!n)return {ok:false,text:'计时已结束'}
    if(!t.end)t.end=Date.now()+ms
    t.mode='running'; text='继续计时'
  }else if(action==='finish'||action==='reset'){
    t.end=0; t.leftMs=t.limit*1000; t.span=t.limit; t.mode='idle'; text='已重置'
  }else if(action==='add'||action==='sub'){
    const diff=action==='add'?60:-60
    const next=Math.min(3599000,Math.max(0,ms+diff*1000))
    if(ms===next)return {ok:false,text:'剩余'+duration(n)}
    if(t.end)t.end=next?t.end+next-ms:0
    t.leftMs=next
    if(!next)t.mode='done'
    else if(t.mode==='idle')t.limit=t.span=next/1000
    else if(t.mode==='done'){t.mode='paused'; t.span=next/1000}
    else t.span=Math.max(next/1000,t.span+(next-ms)/1000)
  }else if(action!=='query')return {ok:false,text:'指令无效'}
  return {ok:true,text:text||'剩余'+duration(seconds())}
}
function padAction(action){
  const d=deck
  if(action==='finish'||action==='close'){
    d.page=-1;d.rest=false;d.answers={};return {ok:true,text:'已关闭课件'}
  }
  if(d.page<0&&['prev','next','break','return','query'].includes(action)){
    return {ok:action==='query',text:'课件未打开'}
  }
  if(action==='break'||action==='return'){
    d.rest=action==='break'
    return {ok:true,text:d.rest?'休息中':'已返回课件'}
  }
  const page={open:0,begin:0,first:0,last:5,wave:1,spectrum:2,summary:5,next:d.page+1,prev:d.page-1,query:d.page}[action]
  if(!Number.isInteger(page))return {ok:false,text:'指令无效'}
  if(page<0||page>5)return {ok:false,text:page<0?'已是首页':'已是末页'}
  if(action==='begin')d.answers={}
  if(action!=='query'){d.page=page;d.rest=false}
  return {ok:true,text:(d.rest?'休息中，':'')+'第'+(page+1)+'页'}
}
let receiver=null, loadingStage=false, pendingStage=null
function receiveStage(data){
  pendingStage=data
  if(!data){
    receiver?.close()
    receiver=null
    publish()
    return
  }
  if(!window.makeStageReceiver){
    if(loadingStage)return
    loadingStage=true
    const script=document.createElement('script')
    script.src='/show-client.js'
    script.onload=()=>{loadingStage=false;receiveStage(pendingStage)}
    script.onerror=()=>{loadingStage=false;status('展示加载失败','请刷新后再连接。')}
    document.head.append(script)
    return
  }
  receiver??=window.makeStageReceiver(pad,cue=>{
    if(paired&&socket?.readyState===WebSocket.OPEN)socket.send(JSON.stringify({cue}))
  })
  receiver.update(data)
  publish()
}
function state(){
  if(pad&&receiver)return receiver.state()
  if(pad)return deck.page<0?'课件未打开':(deck.rest?'休息中 · ':'')+'第'+(deck.page+1)+'页 · '+titles[deck.page]
    + ([1,2].includes(deck.page)?' · '+deck.freq+' Hz':'')
    + (deck.page>=3 && Number.isInteger(deck.answers[deck.page])?' · 选项'+(deck.answers[deck.page]+1):'')
  let s=seconds()
  return ({running:'计时中',paused:'已暂停',idle:'准备计时',done:'时间到'})[timer.mode]+' · '+clock(s)
}
function act(action){
  if(pad&&receiver)return receiver.act(action)
  const reply=pad?padAction(action):phoneAction(action)
  if(reply.ok && action!=='query'){
    save()
    if(pad)slide()
    else showClock()
  }
  return {...reply,state:state()}
}

function timerView(){
  const ticks=Array.from({length:60},(_,i)=>'<line x1="160" x2="160" y1="16" y2="'+(i%5?22:28)+'" transform="rotate('+i*6+' 160 160)" />').join('')
  main.innerHTML=`
    <section class="clock">
      <svg viewBox="0 0 320 320" aria-hidden="true">
        <circle class="base" cx="160" cy="160" r="154"/>
        <circle id="hand" cx="160" cy="160" r="154" transform="rotate(-90 160 160)"/>
        <g class="ticks">${ticks}</g>
      </svg>
      <div id="face">
        <div id="badge" aria-live="polite"></div>
        <h1 id="value" role="timer"></h1>
        <div class="adjust">
          <button data-action="sub" aria-label="减少一分钟">− 1 分</button>
          <button data-action="add" aria-label="增加一分钟">+ 1 分</button>
        </div>
      </div>
    </section>
    <section class="timerControls">
      <div class="presets">
        ${['one','three','five'].map((a,i)=>'<button data-action="'+a+'">'+(1+i*2)+' 分钟</button>').join('')}
      </div>
      <div class="playback">
        <button data-action="reset">重置</button>
        <button class="primary" id="toggle"></button>
      </div>
    </section>`
  showClock()
}
let drawn=''
function showClock(){
  const n=seconds(), mode=timer.mode, stamp=n+'-'+mode+'-'+timer.limit+'-'+timer.span
  if(stamp===drawn)return
  drawn=stamp
  $('value').textContent=clock(n)
  $('badge').textContent=({idle:'准备计时',running:'倒计时中',paused:'已暂停',done:'时间到'})[mode]
  document.body.classList.toggle('late',mode==='done'||(n<=15 && mode==='running'))
  const length=Math.PI*308
  $('hand').style.strokeDasharray=length+' '+length
  $('hand').style.strokeDashoffset=length*(1-n/Math.max(timer.span,n))
  $('toggle').textContent=({idle:'开始',running:'暂停',paused:'继续',done:'重新开始'})[mode]
  $('toggle').dataset.action=({idle:'start',running:'pause',paused:'resume',done:'start'})[mode]
  main.querySelectorAll('.presets button').forEach((el,i)=>el.setAttribute('aria-pressed',timer.limit===60*(1+2*i)))
}

// 80 个 8 kHz 样本恰好覆盖 10 ms。频率步长 100 Hz，和 DFT 的频率格点对齐。
function signal(freq){
  const x=Array.from({length:80},(_,i)=>Math.sin(2*Math.PI*freq*i/8000))
  const peaks=Array.from({length:11},(_,k)=>{
    let re=0,im=0
    x.forEach((v,i)=>{let w=2*Math.PI*i*k/x.length;re+=v*Math.cos(w);im-=v*Math.sin(w)})
    return Math.hypot(re,im)*(k===0?1:2)/x.length
  })
  return {x,peaks}
}
function plot(){
  const f=deck.freq, freq=deck.page===2
  const {x,peaks}=signal(f)
  const peak=100*peaks.indexOf(Math.max(...peaks))
  const width=Math.max(260,$('graph').clientWidth),h=Math.max(128,$('graph').clientHeight)
  const left=30,right=width-35,top=17,bottom=h-31
  const X=u=>left+(right-left)*u, Y=v=>bottom-(bottom-top)*v
  let body=''
  const line=(a,b,c,d,cl='grid')=>'<line x1="'+a+'" y1="'+b+'" x2="'+c+'" y2="'+d+'" class="'+cl+'"/>'
  const dot=(a,b,r=2.1)=>'<circle cx="'+a+'" cy="'+b+'" r="'+r+'"/>'
  const label=(a,b,v,anchor='middle')=>'<text x="'+a+'" y="'+b+'" text-anchor="'+anchor+'">'+v+'</text>'
  for(let i=0;i<=10;i+=2){
    body+=line(X(i/10),top,X(i/10),bottom)
    if(width>480||![2,6].includes(i))body+=label(X(i/10),bottom+21,i*(freq?100:1))
  }
  for(let i=0;i<=2;i++){
    body+=line(left,Y(i/2),right,Y(i/2),'axis')
    body+=label(left-7,Y(i/2)+4,freq?i/2:i-1,'end')
  }
  if(freq){
    peaks.forEach((v,i)=>{
      if(v>.001)body+=line(X(i/10),bottom,X(i/10),Y(v),'peak')
      body+=dot(X(i/10),Y(v),v>.001?5:3)
    })
  }else{
    body+='<polyline points="'+x.map((v,i)=>X(i/80)+','+Y((v+1)/2)).join(' ')+'"/>'
    x.forEach((v,i)=>body+=dot(X(i/80),Y((v+1)/2),width<410?1.2:2.2))
  }
  $('graph').innerHTML=body
  $('readout').textContent=f+' Hz'
  $('result').textContent=freq?'最大幅值对应 '+peak+' Hz':'10 毫秒内有 '+f/100+' 个周期'
  $('graph').setAttribute('aria-label',$('result').textContent)
}
let audio
async function playTone(){
  try{
    audio??=new (window.AudioContext||window.webkitAudioContext)()
    await audio.resume()
    const osc=audio.createOscillator(),gain=audio.createGain(),t=audio.currentTime
    osc.frequency.value=deck.freq
    gain.gain.setValueAtTime(0,t);gain.gain.linearRampToValueAtTime(.09,t+.03)
    gain.gain.setValueAtTime(.09,t+.62);gain.gain.linearRampToValueAtTime(0,t+.68)
    osc.connect(gain);gain.connect(audio.destination);osc.start(t);osc.stop(t+.7)
  }catch{if($('tone'))$('tone').textContent='无法试听'}
}
function lab(spectrum){
  return `<p class="lead">${spectrum?'对这 80 个点做离散傅里叶变换，相邻频点间隔 100 Hz。':'以 8 kHz 采样，取 80 个点。频率越高，相邻的波峰越近。'}</p>
    <div class="chart">
      <div class="legend"><span>${spectrum?'单边幅度 · 局部频谱':'归一化振幅'}</span><strong id="result"></strong></div>
      <svg id="graph" role="img" xmlns="http://www.w3.org/2000/svg"></svg>
      <div class="unit">${spectrum?'频率（Hz）':'时间（ms）'}</div>
    </div>
    <div class="tools">
      <label for="pitch">频率 <b id="readout"></b></label>
      <input type="range" aria-label="信号频率" id="pitch" min="200" max="800" step="100" value="${deck.freq}">
      <button id="tone">试听</button>
      <button data-action="${spectrum?'wave':'spectrum'}">${spectrum?'看波形':'看频谱'}</button>
    </div>`
}
const examples=[
  ['选择一段识别结果，看看电脑会执行什么操作。',[
    ['下一页','指令匹配。平板收到翻页请求，执行后返回新页码。'],
    ['下一夜','字面匹配失败。若只按文字判断，这条指令不会触发翻页。'],
    ['查询剩余时间','指令匹配。手机读取计时器，不会暂停倒计时。']
  ],'以下为课堂例题，点选不会控制设备。'],
  ['试着给同一句播报换个语境。',[
    ['正常报时','还剩一分钟。语速平稳，“一分钟”读清楚就好。'],
    ['鼓励继续','还剩一分钟！语调轻快，句尾略微上扬。'],
    ['提醒收尾','还剩一分钟。稍慢一些，重读“一”。']
  ],'合成模型从文字生成声音。音色让人辨认说话者，语调和停顿帮助传达意思。'],
  ['400 Hz 的正弦信号，10 毫秒内有几个周期？',[
    ['2 个','再算一次。十毫秒是百分之一秒。'],
    ['4 个','答对了。时域图上有四个周期，频谱峰值出现在四百赫兹。'],
    ['40 个','再想想，四十个周期要用一百毫秒。']
  ],'电脑识别语音，终端执行指令并返回结果，电脑再把结果读出来。']
]
function exercise(index){
  const [q,answers,caption]=examples[index]
  return `<p class="lead">${caption}</p><div class="example">
    <h2>${q}</h2><div class="options">
      ${answers.map(([word],i)=>'<button data-option="'+i+'">'+word+'</button>').join('')}
    </div>
    <p id="explain" aria-live="polite"></p></div>`
}
function showAnswer(){
  const option=deck.answers[deck.page]
  if(option===undefined)return
  $('explain').textContent=examples[deck.page-3][1][option][1]
  for(const item of main.querySelectorAll('[data-option]'))item.setAttribute('aria-pressed',Number(item.dataset.option)===option)
}
function slide(){
  const page=deck.page
  if(page<0||deck.rest){
    main.innerHTML=`<section class="cover">
      <div id="badge">${deck.rest?'第 '+(page+1)+' 页 · '+titles[page]:'数字语音处理 · 互动课件'}</div>
      <h1 id="value">${deck.rest?'中场休息':'课堂演示'}</h1>
      <p>${deck.rest?'继续时会回到刚才的页面。':'声音的旅程，共六页。'}</p>
      <button class="primary" data-action="${deck.rest?'return':'open'}">${deck.rest?'继续展示':'打开课件'}</button>
    </section>`
    return
  }
  main.innerHTML=`<section class="slide ${page===0?'intro':''}">
    <div class="row">
      <div id="badge">第 ${two(page+1)} 页　/　06</div>
      <button class="close" data-action="close">关闭课件</button>
    </div>
    <h1 id="value">${titles[page]}</h1>
    ${page===0?`<p class="lead">一句“下一页”，是怎么让平板翻页的？</p>
      <div class="contents">
        ${titles.slice(1).map((name,i)=>'<button data-page="'+(i+1)+'"><small>'+two(i+2)+'</small>'+name+'<span>↗</span></button>').join('')}
      </div>`:page<=2?lab(page===2):exercise(page-3)}
  </section>
  <nav>
    <button data-action="prev" ${page===0?'disabled':''}>上一页</button>
    <div class="pages">${titles.map((name,i)=>'<button aria-label="'+name+'" aria-current="'+(i===page)+'" data-page="'+i+'">'+(i+1)+'</button>').join('')}</div>
    <button class="primary" data-action="${page===5?'first':'next'}">${page===5?'回首页':'下一页'}</button>
  </nav>`
  if($('graph')){plot();$('pitch').oninput=e=>{deck.freq=Number(e.target.value);save();plot();if(!practiceRole)publish()}}
  if($('explain'))showAnswer()
}

let socket,paired=false,delayId=0,lastSent='',serverOffset=0,conflicts=0,probeId=0
function status(label,tip='',retry=false){
  $('network').textContent=label
  $('network').disabled=!retry
  $('network').classList.toggle('online',paired)
  $('notice').hidden=!tip
  $('notice').textContent=tip
}
function publish(){
  const s=state()
  if(paired&&socket?.readyState===WebSocket.OPEN&&s!==lastSent){
    socket.send(JSON.stringify({state:s}));lastSent=s
  }
}
function disconnect(){
  clearInterval(probeId)
  clearTimeout(delayId)
  paired=false
  receiveStage(null)
  const old=socket
  socket=null
  if(old)old.close()
  status('未连接','回到前台后会自动重连。')
}
const recent=new Map()
function connect(){
  if(document.hidden)return
  if(!key)return status('未配对','请使用电脑上的二维码打开本页。')
  disconnect()
  status('连接中')
  const ws=socket=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws')
  let sentAt=Date.now()
  let lastProbe=0, samples=[]
  function probe(){
    if(socket!==ws||!paired||ws.readyState!==WebSocket.OPEN||document.hidden)return
    lastProbe=Date.now()
    ws.send(JSON.stringify({sync:lastProbe}))
  }
  delayId=setTimeout(()=>{if(ws===socket&&!paired)ws.close()},5000)
  ws.onopen=()=>{
    if(socket!==ws)return ws.close()
    sentAt=Date.now()
    ws.send(JSON.stringify({role,key}))
  }
  ws.onmessage=event=>{
    if(socket!==ws||ws.readyState!==WebSocket.OPEN||document.hidden)return
    const d=JSON.parse(event.data)
    if(d.ready){
      // 过慢的握手无法可靠执行短时任务，重新获取服务器时钟。
        if(Date.now()-sentAt>(location.protocol==='https:'?4000:1200)){ws.close();return}
      clearTimeout(delayId)
      if(Number.isFinite(d.now))serverOffset=d.now-(sentAt+Date.now())/2
      conflicts=0
      paired=true
      status('已连接')
      lastSent=''
      publish()
      probe()
      probeId=setInterval(probe,4000)
    }else if(paired&&d.sync===lastProbe&&Number.isFinite(d.now)){
      const end=Date.now(), rtt=end-lastProbe
      if(rtt<0||rtt>15000)return
      // Lowest RTT among recent probes best approximates the server clock.
      samples.push({rtt,offset:d.now-(lastProbe+end)/2})
      if(samples.length>5)samples.shift()
      serverOffset=samples.reduce((a,b)=>a.rtt<b.rtt?a:b).offset
      ws.send(JSON.stringify({rtt}))
    }else if(paired&&Object.hasOwn(d,'stage')){
      receiveStage(d.stage)
    }else if(paired&&d.task&&d.action){
      let result=recent.get(d.task)
      if(!result){
        if(Number.isFinite(d.expires)&&Date.now()+serverOffset>d.expires){
          result={ok:false,text:'任务已过期',state:state()}
        }else result=act(d.action)
        recent.set(d.task,result)
        if(recent.size>50)recent.delete(recent.keys().next().value)
      }
      ws.send(JSON.stringify({task:d.task,...result}))
      lastSent=result.state
    }
  }
  ws.onclose=event=>{
    if(socket!==ws)return
    clearInterval(probeId)
    clearTimeout(delayId)
    paired=false
    receiveStage(null)
    if(event.code===4003)return status('配对失效','请在电脑端重新扫码。')
    if(event.code===4009&&++conflicts>2)return status('重试连接','此终端已被占用。关闭旧页面后，轻点右上角重试。',true)
    status('正在重连','连接中断，仍可在本页操作。')
    delayId=setTimeout(connect,1500)
  }
}
$('network').onclick=()=>{conflicts=0;connect()}
main.onclick=e=>{
  const btn=e.target.closest('button')
  if(!btn||btn.disabled)return
  if(btn.id==='tone')return playTone()
  if(btn.dataset.action)act(btn.dataset.action)
  if(pad&&btn.dataset.page!==undefined){
    deck.page=Number(btn.dataset.page);save();slide()
  }
  if(pad&&btn.dataset.option!==undefined){
    deck.answers[deck.page]=Number(btn.dataset.option)
    showAnswer();save()
  }
  publish()
}
if(pad){
  slide()
  // 保留滚动和缩放手势。滑动频率调节条时不翻页。
  let swipe
  main.addEventListener('touchstart',event=>{
    swipe=null
    if(event.touches.length!==1||deck.rest||deck.page<0||event.target.closest('input,button,label'))return
    const {clientX,clientY}=event.touches[0]
    swipe={x:clientX,y:clientY,page:deck.page}
  },{passive:true})
  main.addEventListener('touchend',event=>{
    if(!swipe||deck.rest||deck.page!==swipe.page)return
    const dx=event.changedTouches[0].clientX-swipe.x,dy=event.changedTouches[0].clientY-swipe.y
    swipe=null
    if(Math.abs(dx)>70&&Math.abs(dx)>2*Math.abs(dy)){act(dx<0?'next':'prev');publish()}
  },{passive:true})
  window.addEventListener('resize',()=>{if($('graph'))plot()})
  document.addEventListener('keydown',e=>{
    if(deck.rest||deck.page<0||e.target.tagName==='INPUT')return
    if(['ArrowRight','ArrowLeft'].includes(e.key)){act(e.key==='ArrowRight'?'next':'prev');publish()}
  })
}else{
  timerView()
  setInterval(()=>{if(!document.hidden){showClock();publish()}},200)
}
if(practiceRole){
  status('本机预演')
  window.previewCommand=act
  document.addEventListener('keydown',e=>{
    if(e.code==='Space' && !e.repeat && e.target.tagName!=='INPUT'){
      e.preventDefault()
      parent.document.getElementById('mic').click()
    }
  })
}else{
document.addEventListener('visibilitychange',()=>{
  if(document.hidden)disconnect()
  else{if(!pad)showClock();connect()}
})
window.addEventListener('pagehide',disconnect)
window.addEventListener('pageshow',e=>{if(e.persisted&&!socket)connect()})
connect()
}
