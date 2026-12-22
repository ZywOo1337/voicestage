/* === Local control and data flow. Only one browser acts as director. === */
const $=id=>document.getElementById(id)
const s=initial()
const view=mount(document,false,run)
let meta={},ws=null,displayTimer,syncTimer,captionTimer,source=null,noisy=null,noise=null,compId=0,compTimer
let recorder=null,starting=false,commandBusy=false,voice=null,voiceSeq=0,voiceUrl='',controller=null,timing=null
let localTime={limit:180,left:180,end:0,paused:false},editing=false
const mobileCommand=['next','prev','first','jump','noise','view','seek','toggle','phrase']
const statements=['每个人，都有独一无二的声音。','同一句话，既能看波形，也能看频谱。','加上噪声，还能听清刚才那句话吗？','我用自己的录音，微调了语音合成模型。','请出一句话，让我的声音来读。','谢谢大家的聆听。']
const ids={open:0,next:1,prev:2,first:3,last:4,query:5,wave:6,spectrum:7,summary:8,close:9,start:10,pause:11,resume:12,reset:13,time:14,one:15,three:16,five:17,add:18,sub:19,begin:20,break:21,return:22,finish:23}
const actions=Object.keys(ids)
const localOnly=location.protocol==='file:'
const origin=localOnly?'http://127.0.0.1:8768':''
if(localOnly)location.replace(origin+'/show.html')
async function request(path,body){
  const r=await fetch('/api/'+path,body===undefined?{}:{method:'POST',body:body instanceof Blob?body:JSON.stringify(body)})
  if(!r.ok)throw Error(r.status===500?'模型运行失败，请回主控检查。':(await r.text()).slice(0,60))
  return r
}
function update(){
  view.update(s)
  if(ws?.readyState===1&&!syncTimer){
    syncTimer=setTimeout(()=>{
      syncTimer=null
      if(ws?.readyState===1){
        // Do not transmit microphone samples or TTS audio. Strip unused plots.
        const snapshot={...s,elapsed:s.playing?performance.now()-s.playStart:0}
        if(snapshot.caption==='已开启双端演示')snapshot.caption=''
        if(s.page!==1)delete snapshot.signal
        ws.send(JSON.stringify(snapshot))
      }
    },60)
  }
}
function tell(text,ms=3200){
  clearTimeout(captionTimer)
  s.caption=text
  update()
  if(ms)captionTimer=setTimeout(()=>{s.caption='';update()},ms)
}
function fail(e){tell(e.message||String(e))}
function connect(){
  if(ws){ws.close();return}
  if(!meta.online?.includes('pad'))return $('pairBox').showModal()
  const conn=ws=new WebSocket('ws://'+location.host+'/api/show-sync')
  conn.onopen=()=>{
    s.cast=true;$('castName').textContent='停止投屏'
    document.querySelector('[data-go=link]').classList.add('casting')
    tell('已开启双端演示');poll()
  }
  conn.onmessage=e=>{
    const {name,value}=JSON.parse(e.data)
    if(name==='view'&&![0,1,2].includes(value))return
    if(name==='seek'&&!(typeof value==='number'&&value>=0&&value<1))return
    if(mobileCommand.includes(name))run(name==='toggle'?'resume':name,value)
  }
  conn.onclose=()=>{
    if(ws!==conn)return
    ws=null;s.cast=false
    $('castName').textContent='投屏'
    document.querySelector('[data-go=link]').classList.remove('casting')
    tell('已回到单机演示');poll()
  }
}
async function poll(){
  try{
    meta=await (await request('info')).json()
    $('ready').textContent=meta.model+'　·　'+meta.speaker
    const ready=meta.vits&&meta.model.includes('Whisper')
    $('modelState').textContent=ready?'模型就绪':meta.model==='未加载'||meta.speaker==='系统试播'?'模型未就绪':'加载模型中'
    $('modelState').classList.toggle('online',ready)
    for(const role of ['pad','phone'])$(role+'State').textContent=meta.online.includes(role)?'已连接':'等待扫码'
    $('cast').disabled=!meta.online.includes('pad')
    if(meta.training)s.train=meta.training
    s.devices=meta.online
    if(s.cast){
      const phone=meta.states.phone||''
      s.timer=phone;s.clock=phone.split(' · ')[1]||''
      s.running=phone.startsWith('计时中');s.paused=phone.startsWith('已暂停')
    }
    update()
  }catch{$('ready').textContent='电脑服务已断开，请重新启动。';$('modelState').textContent='服务已断开';$('modelState').classList.remove('online')}
}
/* === Local WAV, resampled microphone input and controlled white noise === */
function encode(x){
  const raw=new ArrayBuffer(44+x.length*2),v=new DataView(raw)
  for(const [off,text] of [[0,'RIFF'],[8,'WAVEfmt '],[36,'data']])
    for(let j=0;j<text.length;j++)v.setUint8(off+j,text.charCodeAt(j))
  for(const [off,n] of [[4,raw.byteLength-8],[16,16],[24,16000],[28,32000],[40,2*x.length]])v.setUint32(off,n,true)
  for(const [off,n] of [[20,1],[22,1],[32,2],[34,16]])v.setUint16(off,n,true)
  for(let i=0;i<x.length;i++)v.setInt16(44+i*2,Math.round(Math.max(-1,Math.min(1,x[i]))*32767),true)
  return new Blob([raw],{type:'audio/wav'})
}
function samples(raw){
  const d=new DataView(raw)
  let i=12
  while(i+8<=raw.byteLength){
    const size=d.getUint32(i+4,true)
    if(d.getUint32(i)===0x64617461)return Float32Array.from(new Int16Array(raw,i+8,size/2),v=>v/32768)
    i+=8+size+size%2
  }
  throw Error('无法读取这段音频')
}
function peaks(x,n=284){
  const p=Array(n).fill(0)
  for(let i=0;i<x.length;i++){
    const k=Math.floor(i*n/x.length)
    p[k]=Math.max(p[k],Math.round(Math.abs(x[i])*255))
  }
  return p
}
function mix(){
  if(!source)return
  let max=0
  const level=Math.pow(10,-s.snr/20)
  const y=source.map((v,i)=>{const a=v+level*noise[i];max=Math.max(max,Math.abs(a));return a})
  noisy=y.map(v=>v*.86/max)
  s.peaks=peaks(noisy)
  s.words=[];s.compare='准备对比'
  clearTimeout(compTimer);compId++
  if(s.page===2)compTimer=setTimeout(compare,450)
}
async function compare(){
  clearTimeout(compTimer)
  if(!noisy)return
  const id=++compId
  s.compare='两个模型正在识别…';update()
  try{
    const {words,ms}=await (await request('show-analysis?compare=1',encode(noisy))).json()
    if(id!==compId)return
    s.words=words;s.compare='同一段音频　 ·　 '+ms+' ms'
    if(!s.fromPhone&&!s.customText){
      const db=s.snr<0?'负'+Math.abs(s.snr):s.snr
      s.line=words[1]==='未识别'?'刚才的噪声，盖住了那句话。':('信噪比'+db+'分贝，我听到的是“'+words[1]+'”。').slice(0,36)
      s.trace='根据第三幕的实测结果生成，可在下方改写'
      $('line').value=s.line;s.out=[]
    }
    update()
  }catch(e){
    if(id!==compId)return
    if(e.message.includes('上一组'))compTimer=setTimeout(compare,600)
    else{s.compare=e.message;update()}
  }
}
async function setSample(x,title){
  const data=await (await request('show-analysis',encode(x))).json()
  source=x;s.signal=data;s.source=title
  // A repeatable Gaussian realization. Normalize its RMS before applying the SNR.
  let seed=2067,power=0,energy=0
  const random=()=>((seed=(1664525*seed+1013904223)>>>0)+1)/4294967297
  noise=x.map(v=>{
    const n=Math.sqrt(-2*Math.log(random()))*Math.cos(2*Math.PI*random())
    power+=v*v;energy+=n*n;return n
  }).map(n=>n*Math.sqrt(power/energy))
  if(!s.customText&&!s.fromPhone){
    s.line='让我的声音，读一句你写的话。';$('line').value='';s.out=[];s.trace=''
  }
  mix();update()
}
async function exampleClip(){await setSample(samples(await (await request('show-sample')).arrayBuffer()),'留出录音「下一页」')}
async function record(kind){
  if(starting||commandBusy)return
  if(recorder){
    const r=recorder;recorder=null
    clearTimeout(r.expire);r.shutdown();s.mic=[]
    document.querySelectorAll('[data-go=mic],.record').forEach(b=>b.classList.remove('hot'))
    $('speak').querySelector('span').textContent='说指令'
    document.querySelectorAll('.record').forEach(b=>b.textContent='录音取样')
    if(r.size<4800)return tell('这段太短了，请再说一次。')
    const x=new Float32Array(r.size)
    let at=0
    for(const a of r.parts){x.set(a,at);at+=a.length}
    commandBusy=true
    try{
      if(r.kind==='record'){
        await setSample(x,'现场录音')
        tell('已采集 '+s.signal.duration+' 秒，进入第二幕查看波形。')
        if(s.page===1)tell('已换成刚录的声音')
      }else{
        const begin=performance.now()
        tell('正在识别指令…',0)
        const speech=await (await request('asr'+(s.cast?'':'?practice=1'),encode(x))).json()
        if(speech.id<0)return tell('未匹配到指令，请试试“下一页”。')
        await perform(actions[speech.id],speech,begin)
      }
    }finally{commandBusy=false}
    return
  }
  stop();starting=true
  let stream,audio
  const shutdown=()=>{stream?.getTracks().forEach(t=>t.stop());audio?.close()}
  try{
    stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,deviceId:localStorage.inputId||undefined}})
    audio=new AudioContext({sampleRate:16000})
    await audio.resume()
    await audio.audioWorklet.addModule('/worklet.js')
    if(audio.sampleRate!==16000)throw Error('请使用电脑上的 Edge 打开演示。')
    const node=new AudioWorkletNode(audio,'input-blocks')
    const current=recorder={kind,parts:[],size:0,shutdown}
    let last=0
    node.port.onmessage=e=>{
      if(recorder!==current)return
      current.parts.push(e.data);current.size+=e.data.length
      if(current.size-last>1350){
        last=current.size
        s.mic=peaks(e.data,64);update()
      }
    }
    audio.createMediaStreamSource(stream).connect(node).connect(audio.destination)
    current.expire=setTimeout(()=>run(kind),6000)
    document.querySelectorAll('[data-go='+kind+']').forEach(b=>b.classList.add('hot'))
    if(kind==='mic')$('speak').querySelector('span').textContent='停止'
    else document.querySelectorAll('.record').forEach(b=>b.textContent='停止取样')
    tell(kind==='mic'?'请说指令，再按空格结束':'正在取样，再点一次结束，最长 6 秒。',0)
  }catch(e){recorder=null;shutdown();tell('无法录音，请检查电脑麦克风权限。')}
  finally{starting=false}
}

/* === Synthesized voice and the measured playback envelope === */
function stop(finished=false){
  $('commentLabel').textContent='听讲解'
  if(timing){
    const {task,first_ms,start}=timing
    timing=null
    request('timing',{task,first_ms,voice:meta.speaker,interrupted:!finished,total_ms:finished?Math.round(performance.now()-start):null}).catch(()=>{})
  }
  voiceSeq++;controller?.abort()
  if(voice){voice.pause();voice=null}
  if(voiceUrl)URL.revokeObjectURL(voiceUrl)
  voiceUrl='';s.status='';s.rendering=false;s.playing=false;s.outLive=[]
  clearInterval(displayTimer);update()
}
async function play(text,style='自然',clip=null,command=null){
  if(recorder||starting)return
  stop()
  const token=voiceSeq,show=!clip&&!command&&s.page===4
  $('commentLabel').textContent='停止'
  if(command?.task)timing={...command,first_ms:null}
  let file=clip
  try{
    if(!clip){
      controller=new AbortController()
      s.rendering=true
      if(show){s.line=text;s.out=[];s.trace='';s.status='正在用我的音色合成…';update()}
      else tell('正在合成讲解…',0)
      const res=command?.task?await fetch('/api/synth/'+command.task,{signal:controller.signal}):
        await fetch('/api/audition',{method:'POST',signal:controller.signal,body:JSON.stringify({text,style,live:true})})
      if(!res.ok)throw Error(res.status===503?'音色正在加载，请稍后重试。':'合成失败，请试试更短的句子。')
      file=await res.blob()
      if(token!==voiceSeq)return
      if(show){
        const match=res.headers.get('X-Training-Match'),ms=+res.headers.get('X-Render-Ms')
        s.trace=(match==='no'?'训练集未匹配到整句　 ·　 ':match==='yes'?'训练集中有同句　 ·　 ':'')+style+'　 ·　 合成 '+(ms/1000).toFixed(2)+' 秒'
      }
    }
    const pcm=samples(await file.arrayBuffer())
    if(token!==voiceSeq)return
    const envelope=peaks(pcm)
    s.rendering=false;s.status=''
    voiceUrl=URL.createObjectURL(file)
    voice=new Audio(voiceUrl)
    voice.onended=()=>{if(voiceSeq===token){stop(true);tell('')}}
    await voice.play()
    if(token!==voiceSeq)return
    if(timing)timing.first_ms=Math.round(performance.now()-timing.start)
    if(show){
      s.playStart=performance.now();s.playLength=voice.duration*1000
      s.playKey=Date.now();s.out=envelope;s.playing=true;s.caption=''
    }else if(!clip)tell(text,Math.ceil(voice.duration*1000)+250)
    if(s.page===0){
      displayTimer=setInterval(()=>{
        const pos=Math.floor(voice.currentTime/voice.duration*envelope.length)
        s.outLive=envelope.slice(Math.max(0,pos-10),pos+10);update()
      },110)
    }
    update()
  }catch(e){if(token===voiceSeq){stop();fail(e)}}
}
function speakLine(){
  if(s.rendering||s.playing)return stop()
  const text=$('line').value.trim()||s.line
  if(!text||text.length>36)return tell('请填写 1 到 36 个字。')
  s.customText=true
  return play(text,$('tone').value)
}
$('phrase').onsubmit=e=>{e.preventDefault();speakLine()}
$('line').oninput=()=>{
  stop();s.customText=true;s.fromPhone=false;s.out=[]
  s.line=$('line').value.trim()||'让我的声音，读一句你写的话。'
  s.trace='';update()
}
/* === Controls shared by the browser, commands and paired devices === */
function tick(){
  if(s.cast)return
  if(localTime.end){
    localTime.left=Math.max(0,Math.ceil((localTime.end-Date.now())/1000))
    if(!localTime.left)localTime.end=0
  }
  s.running=!!localTime.end;s.paused=localTime.paused
  const stamp=clock(localTime.left)
  const label=(s.running?'计时中':s.paused?'已暂停':localTime.left?'准备计时':'时间到')+' · '+stamp
  if(label!==s.timer){s.timer=label;s.clock=s.running||s.paused?stamp:'';update()}
}
function timer(action){
  const t=localTime
  if(['one','three','five'].includes(action))t.limit={one:60,three:180,five:300}[action]
  if(['one','three','five','reset','finish','start','begin'].includes(action)){
    t.left=t.limit;t.end=0;t.paused=false
  }
  if(['pause','break'].includes(action)){t.end=0;t.paused=t.left>0}
  if(['sub','add'].includes(action)){
    t.left=Math.max(0,Math.min(3599,t.left+(action==='sub'?-60:60)))
    if(t.end)t.end=t.left?Date.now()+t.left*1000:0
    else if(!t.paused&&t.left)t.limit=t.left
  }
  if(['start','begin','return','resume'].includes(action)&&t.left){t.end=Date.now()+t.left*1000;t.paused=false}
  tick()
}
function entered(){
  clearTimeout(compTimer)
  if(s.page===2&&!s.words.length&&noisy)mix()
  s.caption='';update()
}
let dispatching=false
async function perform(action,speech,start=performance.now()){
  if(dispatching)return
  stop()
  dispatching=true
  try{
    let r
    if(s.cast&&action in ids){
      r=await (await request('run',{id:ids[action],task:speech?.task,mode:'live'})).json()
      if(!r.ok){
        if(r.replies?.find(o=>o.device==='pad'&&o.ok))move(s,action)
        tell(r.text)
        if(speech)play(r.spoken,r.style,null,{task:r.task,start})
        await poll();return
      }
      if(ids[action]>=10)await poll()
    }else if(ids[action]>=10)timer(action)
    const err=move(s,action)
    if(err)return tell(err)
    entered()
    if(speech||action==='begin'){
      let line=statements[s.page]
      if(r)line=r.spoken
      else if(ids[action]>=10&&ids[action]<20){
        const m=Math.floor(localTime.left/60),sec=localTime.left%60
        line=(m?m+'分':'')+(sec||!m?sec+'秒':'钟')
        line='计时器显示'+line+'。'
      }else if(action==='finish'||s.closed)line='展示结束，谢谢大家。'
      else if(action==='break')line='先休息一下。'
      else if(action==='query')line='现在是第'+(s.page+1)+'幕，'+names[s.page]+'。'
      else if(action==='spectrum')line='这是刚才那段声音的频谱。'
      tell(speech?.command||'开始展示')
      play(line,r?.style||(action==='begin'?'轻快':'自然'),null,{task:r?.task,start})
    }
  }finally{dispatching=false}
}
function edit(){
  editing=!editing
  const max={brand:3,opening:23,noise:10,signal:8,learning:9,question:27,finale:6}
  for(const el of document.querySelectorAll('[data-edit]')){
    el.contentEditable=editing?'plaintext-only':'false'
    if(!editing){
      const key=el.dataset.edit
      s.titles[key]=el.textContent.trim().slice(0,max[key])||el.dataset.default
    }
  }
  if(!editing)localStorage.showTitles=JSON.stringify(s.titles)
  tell(editing?'点选标题进行编辑，按 E 保存。':'标题已保存在本机。')
}
async function run(name,v){
  try{
    if(['record','mic'].includes(name))return await record(name)
    if(recorder||starting||commandBusy)return
    if(name==='help')return $('help').open?$('help').close():$('help').showModal()
    if(name==='pairClose')return $('pairBox').close()
    if(name==='cast'){$('pairBox').close();return connect()}
    if(name==='nativePair'){
      $('pairHint').textContent='正在打开配对页面。扫码完成后回到这里，点击“开始投屏”。结束后在配对页面关闭公网连接。'
      window.chrome.webview.postMessage('pair')
      return
    }
    if(name==='link')return connect()
    if(name==='full'){
      if(document.fullscreenElement)return await document.exitFullscreen()
      return await document.documentElement.requestFullscreen()
    }
    if(name==='jump'||name==='phrase'){
      stop()
      s.closed=s.rest=false
      if(name==='phrase'){
        s.page=4;s.line=v.trim();s.fromPhone=true;s.out=[];s.trace='手机出题　 ·　 等待讲者确认'
        $('line').value=s.line
      }else s.page=v
      return entered()
    }
    if(name==='view'){s.view=v;return update()}
    if(name==='seek'){s.pos=v;return update()}
    if(name==='test')return await compare()
    if(name==='noise'){
      if(s.page!==2){stop();s.page=2;s.closed=s.rest=false}
      s.snr=v;mix();return update()
    }
    if(name==='sample')return await exampleClip()
    if(name==='listen'){
      if(!source)return tell('正在载入录音。')
      return await play('',null,encode(s.page===2?noisy:source))
    }
    if(name==='comment'){
      if(s.playing||voice||s.rendering)return stop()
      if(s.page===4)return await speakLine()
      return await play(s.page===0?s.titles.opening||statements[0]:statements[s.page])
    }
    if(s.closed||s.rest){
      if(name!=='resume')return
      return await perform(s.closed?'open':'return')
    }
    if(name==='timer')name=s.running?'pause':s.paused?'resume':'start'
    if(name==='next'&&s.page===5)name='first'
    await perform(name)
  }catch(e){fail(e)}
}
document.addEventListener('keydown',e=>{
  if(e.isComposing||e.repeat||e.ctrlKey||e.altKey||e.metaKey||document.querySelector('dialog[open]')||e.target.matches('input,select,textarea'))return
  if(e.code==='KeyE'&&(!e.target.isContentEditable||e.key==='e')){e.preventDefault();edit();return}
  if(editing&&e.key==='Escape'){edit();return}
  if(editing)return
  if(e.key==='Escape')return stop()
  const name=({ArrowRight:'next',PageDown:'next',ArrowLeft:'prev',PageUp:'prev',Space:'mic',KeyF:'full',Home:'first',End:'last',KeyR:'record'})[e.code]
  if(name){e.preventDefault();run(name)}
})
if(window.chrome?.webview){
  $('nativePair').hidden=false
  $('pairHint').textContent='开启后会建立临时公网连接。请在配对页面分别扫码，结束时点“关闭公网连接”。原始录音和模型留在本机。'
}
let hideTimer
function wake(){
  $('stage').classList.remove('quiet')
  clearTimeout(hideTimer)
  if(document.fullscreenElement)hideTimer=setTimeout(()=>{
    if(!recorder&&!editing&&!document.querySelector('dialog[open]')&&!document.activeElement.matches('input,select'))$('stage').classList.add('quiet')
  },3500)
}
for(const type of ['pointermove','pointerdown','fullscreenchange','keydown','focusout'])document.addEventListener(type,wake)
window.addEventListener('pagehide',()=>{recorder?.shutdown();ws?.close();stop()})
for(const el of document.querySelectorAll('[data-edit]'))el.dataset.default=el.textContent
try{s.titles=JSON.parse(localStorage.showTitles||'{}')}catch{}
view.update(s)
if(!localOnly){
  poll();setInterval(poll,1300);setInterval(tick,300)
  exampleClip().catch(fail)
}

