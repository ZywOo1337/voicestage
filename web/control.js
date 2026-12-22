let cmds=[],view='home',urls={},modelReady=false,vits=false,voiceLabel='',player=null,autoPlayEnd=null
let logEntries=[],mode='all',offset=0,logSeq=0
const deviceNames={pad:['iPad','演示课件'],phone:['iPhone','倒计时']}
let practicing=false, previewSound=null, previewUrl='', pollStarted=0
// 复用终端的课件、计时与回执逻辑。预演没有配对令牌，也不建立真机连接。
function loadScreens(){
  const holder=document.querySelector('.screens')
  holder.replaceChildren()
  for(const role of ['pad','phone']){
    const box=make('div',holder,'','screen '+role)
    const frame=make('iframe',box)
    frame.title=role==='pad'?'平板课件':'手机计时'
    frame.dataset.practice=role
    frame.srcdoc=`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><link rel="stylesheet" href="/remote.css">
      <body><header><strong id="role"></strong><button id="network" disabled></button></header>
      <aside id="notice" hidden></aside><main id="content"></main><footer>点击屏幕也可操作</footer>
      <script src="/screen.js"></script></body></html>`
  }
  scaleScreens()
}
function scaleScreens(){
  for(const box of document.querySelectorAll('.screen')){
    const w=box.clientWidth, h=box.clientHeight
    if(!w||!h)continue
    const k=Math.min(w/(box.classList.contains('pad')?830:345),h/665)
    const frame=box.firstElementChild
    frame.style.width=w/k+'px'
    frame.style.height=h/k+'px'
    frame.style.transform='scale('+k+')'
  }
}
new ResizeObserver(scaleScreens).observe(document.querySelector('.screens'))
function practice(on){
  if(busy||active)return error('请先结束当前操作。')
  stopPlayback()
  resetAir()
  practicing=on
  $('stage').classList.toggle('practice',on)
  $('practice').setAttribute('aria-pressed',String(on))
  $('practice').textContent=on?'退出预演':'本机预演'
  $('sim').hidden=!on
  $('micState').textContent=on?'本机预演':'待机'
  $('micState').className='dot'
  $('clock').textContent='00:00.0'
  plot($('wave'))
  $('result').textContent=on?'说「开始展示」':'按空格，说出指令'
  $('feedback').textContent=on?'也可点击下方指令':'例如「打开课件」或「开始计时」'
  for(const b of document.querySelectorAll('.chosen'))b.classList.remove('chosen')
  if(on){
    loadScreens()
    window.scrollTo(0,0)
  }else document.querySelector('.screens').replaceChildren()
  if(view==='stage')window.history.replaceState(null,'',on?'#practice':'#stage')
}
$('practice').onclick=()=>practice(!practicing)
$('tryPractice').onclick=$('simReset').onclick=()=>practice(true)
for(const name of ['开始展示','展示波形','展示频谱','查询剩余时间','结束展示']){
  make('button',$('simQuick'),name).onclick=()=>{
    const command=cmds.find(c=>c.name===name)
    if(command)execute(command.id)
  }
}
function simulate(command,options){
  const roles=command.target==='both'?['pad','phone']:[command.target]
  const screens=roles.map(role=>document.querySelector('iframe[data-practice="'+role+'"]').contentWindow)
  if(!screens.every(s=>typeof s.previewCommand==='function'))throw Error('预演屏幕正在加载，请稍后重试。')
  const replies=screens.map(s=>s.previewCommand(command.action))
  return api('preview-feedback',{...options,replies})
}
let lastLine=null
if(localStorage.voiceMode==='brief')$('voiceMode').value='brief'
function resetAir(){
  lastLine=null
  $('caption').textContent=$('voiceMode').value==='live'?'翻页、调频或计时后，听听设备的反馈。':'常用短句会复用合成音频。'
  $('airStatus').textContent=''
  $('again').hidden=$('stopAir').hidden=true
}
$('voiceMode').onchange=()=>{
  stopPlayback()
  localStorage.voiceMode=$('voiceMode').value
  resetAir()
}
resetAir()
function showLine(r){
  lastLine={spoken:r.spoken,style:r.style}
  $('caption').textContent=r.spoken
  $('airStatus').textContent='自动播报已关'
  $('again').hidden=false
}
function pendingLine(r){
  $('stopAir').hidden=false
  $('again').hidden=true
  $('airStatus').textContent=r.live?'正在现场合成…':'正在准备短句…'
}
function finishLine(message){
  $('airStatus').textContent=message
  $('stopAir').hidden=true
  $('again').hidden=!lastLine
}
function airTiming(r,ms){
  return (r.live?'现场合成':'简短回执')+' · '+r.style+' · '+(ms/1000).toFixed(2)+' 秒起播'
}
let trainingData=null
function trainingInfo(data){
  $('identity').hidden=!data
  if(!data){trainingData=null;return}
  if(trainingData?.base===data.base && trainingData.count===data.count && trainingData.best===data.best)return
  trainingData=data
  const short=data.base.replace('-12Hz','').replace('-Base','')
  $('voiceOrigin').textContent=data.count+' 段本人录音  ·  '+short+'  ·  LoRA 微调'
  $('baseTraining').textContent='我用手机录制了三种语气，在 '+data.device+' 上微调了 '+data.base+'。'
  $('voicefacts').replaceChildren()
  for(const [title,value] of [['训练录音',data.count+' 段'],['录音时长',Math.floor(data.seconds/60)+' 分 '+data.seconds%60+' 秒'],['可训练参数',data.trainable.toLocaleString('en-US')]]){
    const item=make('div',$('voicefacts'))
    make('b',item,value)
    make('span',item,title)
  }
  $('corpusInfo').textContent=Object.entries(data.styles).map(([k,n])=>k+' '+n+' 段').join('，')+'。另用 '+data.validation+' 段录音做验证。'
  $('lossTable').replaceChildren()
  for(const row of data.losses){
    const best=row.epoch===data.best
    const tr=make('tr',$('lossTable'),'',best?'best':'')
    make('td',tr,row.epoch?'第 '+row.epoch+' 轮'+(best?' · 已加载':''):'微调前')
    make('td',tr,row.train?.toFixed(4)||'—')
    make('td',tr,row.val.toFixed(4))
  }
  $('bestInfo').textContent='共训练 '+data.epochs+' 轮。第 '+data.best+' 轮验证损失最低，已核对这一轮与当前 LoRA 权重文件一致。'
}
$('trainDetails').onclick=()=>$('training').showModal()
function openDemo(){
  $('voiceMode').value='live'
  $('voiceMode').onchange()
  if(practicing)window.history.replaceState(null,'','#live')
  if($('airForm').hidden)$('openAir').click()
  $('airInput').focus({preventScroll:true})
}
$('tryNew').onclick=()=>{$('training').close();if(view==='stage')openDemo();else{navigate('synth');$('fullText').focus()}}
async function displayEvidence(blob, headers, request){
  const key=headers.get('X-PCM-ID')
  if(!key)return
  const view=new DataView(await blob.arrayBuffer())
  if(request.signal.aborted)return
  let p=12
  while(p+8<=view.byteLength && view.getUint32(p)!==0x64617461){
    const len=view.getUint32(p+4,true)
    p+=8+len+(len%2)
  }
  if(p+8>=view.byteLength)return
  const pcm=new Int16Array(view.buffer,p+8,Math.floor(view.getUint32(p+4,true)/2))
  const canvas=$('outWave'),pen=canvas.getContext('2d'),w=canvas.width,h=canvas.height
  pen.clearRect(0,0,w,h)
  pen.fillStyle='#187965'
  for(let i=0;i<w;i+=4){
    let peak=0
    for(let j=Math.floor(i*pcm.length/w);j<Math.floor((i+4)*pcm.length/w);j++)peak=Math.max(peak,Math.abs(pcm[j]))
    const height=Math.max(2,h*peak/32768)
    pen.fillRect(i,(h-height)/2,3,height)
  }
  const matched=headers.get('X-Training-Match')==='yes'
  $('match').textContent=(matched?'训练集中有同句':'训练集未匹配到整句')+' · '+(headers.get('X-PCM-Match')==='yes'?'与训练录音完全相同':'无完全相同的训练录音')
  $('renderTime').textContent='合成 '+(Number(headers.get('X-Render-Ms'))/1000).toFixed(2)+' 秒'
  $('audioStamp').textContent='音频 '+key
  $('saveNew').href=previewUrl
  $('saveNew').download='现场合成-'+key+'.wav'
  $('evidence').hidden=false
}
async function playAudio(r,onStart,onEnd){
  const request=previewSound=new AbortController()
  try{
    if(!vits)throw Error('请等本地合成模型就绪后再试。')
    const res=r.task?await fetch('/api/synth/'+r.task,{signal:request.signal}):
      await fetch('/api/audition',{method:'POST',body:JSON.stringify({text:r.spoken,style:r.style,live:r.live}),signal:request.signal})
    if(!res.ok)throw Error(res.status===400?await res.text():'合成失败，请缩短句子后再试。')
    const audio=await res.blob()
    if(request.signal.aborted)return
    previewUrl=URL.createObjectURL(audio)
    player=new Audio(previewUrl)
    player.onplaying=()=>{if(!request.signal.aborted)onStart()}
    player.onended=()=>{if(!request.signal.aborted)onEnd()}
    if(r.live)displayEvidence(audio,res.headers,request).catch(()=>{})
    await player.play()
  }catch(e){if(!request.signal.aborted){onEnd(true);finishLine('未播出');error(e)}}
}
function previewVoice(r,start=performance.now()){
  pendingLine(r)
  playAudio(r,()=>{$('airStatus').textContent=airTiming(r,performance.now()-start)},()=>finishLine($('airStatus').textContent))
}
function insertLine(spoken,style){
  if(busy||active)return error('请先结束当前操作。')
  if(!spoken)return error('请先输入一句中文。')
  stopPlayback()
  const r={spoken,style,live:true}
  showLine(r)
  previewVoice(r)
}
$('again').onclick=()=>{if(lastLine)insertLine(lastLine.spoken,lastLine.style)}
$('stopAir').onclick=()=>stopPlayback()
$('openAir').onclick=()=>{
  $('airForm').hidden=!$('airForm').hidden
  $('openAir').setAttribute('aria-expanded',String(!$('airForm').hidden))
  if(!$('airForm').hidden)$('airInput').focus()
}
$('airForm').onsubmit=e=>{
  e.preventDefault()
  insertLine($('airInput').value.trim(),$('airStyle').value)
}
$('sayTime').onclick=()=>{
  const d=new Date()
  const part=n=>(n<10?'零':'')+n
  insertLine('现在是'+d.getHours()+'点'+part(d.getMinutes())+'分'+part(d.getSeconds())+'秒。',$('airStyle').value)
}
$('explainPage').onclick=()=>{
  const q=cmds.find(c=>c.target==='pad'&&c.action==='query')
  if(q)execute(q.id,performance.now(),null,true)
}
for(const [role,[label,task]] of Object.entries(deviceNames)){
  const box=make('div',$('classDevices'),'','device')
  const div=make('div',box)
  make('b',div,label)
  make('p',div,task).id=role+'State'
  make('span',div,'等待扫码','dot').id=role
  const code=make('button',box,'','qr')
  code.title='放大二维码或在本机预演'
  const img=make('img',code)
  img.alt=label+' 配对二维码'
  img.src='/qr/'+role
  code.onclick=()=>{
    $('pairName').textContent=label+' · '+task
    $('largeQR').src=img.src
    $('copyURL').textContent='复制此设备链接'
    $('copyURL').onclick=async()=>{
      try{await navigator.clipboard.writeText(urls[role]);$('copyURL').textContent='已复制'}
      catch{prompt('复制链接',urls[role])}
    }
    $('preview').onclick=()=>{$('pair').close();practice(true)}
    $('pair').showModal()
  }
}
$('settings').onclick=()=>{
  if(busy||active)return
  clearTimeout(autoTimer)
  $('listen').pause()
  stopPlayback()
  desk.stop()
  devices().catch(error)
  $('config').showModal()
}
$('config').onclose=()=>$('demo').pause()
$('audition').onclick=async()=>{
  const btn=$('audition'),demo=$('demo')
  const text=$('sayText').value.trim()
  if(!text)return $('sayStatus').textContent='输入一句中文再试听。'
  btn.disabled=true
  $('sayStatus').textContent='正在合成…'
  $('download').hidden=demo.hidden=true
  demo.pause()
  const start=performance.now()
  try{
    const res=await fetch('/api/audition',{method:'POST',body:JSON.stringify({text,style:$('style').value,live:true})})
    if(!res.ok)throw Error(res.status===500?'合成失败，请缩短句子再试。':await res.text())
    const blob=await res.blob()
    if(demo.src.startsWith('blob:'))URL.revokeObjectURL(demo.src)
    $('download').href=demo.src=URL.createObjectURL(blob)
    $('download').hidden=demo.hidden=false
    $('sayStatus').textContent='生成用时 '+((performance.now()-start)/1000).toFixed(2)+' 秒'
    if($('config').open)await demo.play()
  }catch(e){$('sayStatus').textContent=e.message}
  finally{btn.disabled=false}
}
$('help').onclick=()=>navigate('devices')
for(const b of document.querySelectorAll('.close')) b.onclick=()=>b.closest('dialog').close()
async function status(){
  const seq=++pollStarted
  try{
    const response=await fetch('/api/info',{signal:AbortSignal.timeout(3500)})
    if(!response.ok)throw Error()
    const state=await response.json()
    if(seq!==pollStarted)return
    const reconnect=!$('offline').hidden
    $('offline').hidden=true
    if(reconnect){
      if(!cmds.length){location.reload();return}
      if(!busy&&!active&&clip&&blocked&&!trial){
        busy=true
        try{await review(clip,false,true)}finally{busy=false}
      }
      logs()
    }
    vits=state.vits
    trainingInfo(state.training)
    voiceLabel=state.speaker
    modelReady=!['正在加载','未加载'].includes(state.model)
    if(!busy&&!active){
      $('mic').disabled=!modelReady
      if(!modelReady)$('mic').textContent=state.model==='未加载'?'识别未加载':'识别加载中…'
      else if(!$('mic').querySelector('svg'))micIdle()
    }
    desk.info(state)
    $('voiceLabel').textContent=voiceLabel
    $('compareVoice').hidden=!state.comparison
    $('compareQwen').hidden=!state.qwenAB
    $('compareVoice').textContent=state.qwenSize?'对比本人原声、VITS 和千问 0.6B ↗':'对比本人原声、上一版和新版 ↗'
    $('tuneNote').textContent=voiceLabel.includes('已微调')?'已加载个人参数，试听使用所选语气。':'基础音色仅用于调试。微调前，三种语气只改变节奏等合成参数。'
    $('model').textContent=state.model
    if(urls.pad&&urls.pad!==state.urls.pad){
      for(const r in deviceNames) $(r).closest('.device').querySelector('img').src='/qr/'+r+'?v='+Date.now()
      if($('pair').open)$('pair').close()
    }
    urls=state.urls
    const localOnly=state.lan==='127.0.0.1'
    $('address').textContent=localOnly?'跨网请使用公网配对':state.lan
    $('count').textContent=state.online.length+' / 2 已连接'
    $('tryPractice').hidden=state.online.length===2
    for(const r in deviceNames){
      const ok=state.online.includes(r)
      $(r).closest('.device').querySelector('.qr').hidden=localOnly
      $(r).textContent=ok?'已连接':localOnly?'等待连接':'等待扫码'
      $(r).className=ok?'dot ok':'dot'
      $(r+'State').textContent=ok&&state.states[r]?state.states[r]:deviceNames[r][1]
    }
  }catch{
    if(seq!==pollStarted)return
    modelReady=vits=false
    desk.info(null)
    $('offline').hidden=false
    $('count').textContent='主控已断开'
    for(const r in deviceNames){$(r).textContent='未知';$(r).className='dot'}
  }
}
function stopPlayback(){
  if(!$('stopAir').hidden)finishLine('已停止')
  $('evidence').hidden=true
  previewSound?.abort()
  if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=''}
  if(autoPlayEnd)autoPlayEnd(true)
  if(player){player.pause();player=null}
  window.speechSynthesis?.cancel()
}
$('speak').onchange=()=>{
  localStorage.muted=$('speak').checked?'0':'1'
  if(!$('speak').checked)stopPlayback()
}
$('speak').checked=localStorage.muted!=='1'
function feedbackVoice(r,start){
  stopPlayback()
  if(!vits&&r.live)return finishLine('本地音色尚未就绪')
  pendingLine(r)
  const useVits=vits
  let first=null,closed=false
  const voice=useVits?voiceLabel:'系统试播'
  const onStart=()=>{
    if(closed)return
    first??=Math.round(performance.now()-start)
    $('airStatus').textContent=useVits?airTiming(r,first):'系统试播'
  }
  function onEnd(interrupted=false){
    if(closed)return
    closed=true
    autoPlayEnd=null
    finishLine(interrupted?'已中断':$('airStatus').textContent)
    api('timing',{task:r.task,first_ms:first,total_ms:interrupted?null:Math.round(performance.now()-start),voice,interrupted})
      .then(logs).catch(error)
  }
  function onFail(){
    if(closed)return
    error(useVits?'合成播放失败，请检查本地模型。':'系统试播不可用，请检查中文语音包。')
    onEnd(true)
  }
  autoPlayEnd=onEnd
  if(useVits){
    playAudio(r,onStart,onEnd)
  }else if(window.speechSynthesis){
    const utter=new SpeechSynthesisUtterance(r.spoken)
    utter.lang='zh-CN'
    utter.onstart=onStart
    utter.onend=()=>onEnd()
    utter.onerror=onFail
    speechSynthesis.speak(utter)
  }else onFail()
}
async function execute(id,start=performance.now(),speech=null,explain=false){
  if(busy||active)return
  busy=true
  $('mic').disabled=true
  try{
    stopPlayback()
    $('result').textContent=cmds[id].name
    $('feedback').textContent='正在等待设备回执…'
    $('micState').textContent=speech?'语音指令':'手动操作'
    if(!speech){plot($('wave'));$('clock').textContent='00:00.0'}
    for(const [i,b] of [...document.querySelectorAll('.group button')].entries()) b.classList.toggle('chosen',id===i)
    const options={id,task:speech?.task,mode:$('voiceMode').value,explain}
    const r=practicing?await simulate(cmds[id],options):await api('run',options)
    showLine(r)
    if(explain)$('result').textContent='讲这一页'
    $('feedback').textContent=r.text+(speech?.match==='homophone'?'　（同音匹配，原文「'+speech.text+'」）':'')
    $('micState').className='dot '+(r.ok?'ok':'')
    $('micState').textContent+=(r.ok?' · 已执行':' · 未完成')
    if(practicing){
      $('micState').textContent='预演 · '+(r.ok?'已执行':'未完成')
      if(explain||$('speak').checked)previewVoice(r,start)
      return
    }
    if(explain||$('speak').checked)feedbackVoice(r,start)
    logs()
    status()
  }catch(e){error(e);$('feedback').textContent=practicing?'本机预演未完成。':'未收到主控回复。'}
  finally{busy=false;$('mic').disabled=false}
}
const displayTime=r=>new Date(r.time*1000).toLocaleTimeString('zh-CN',{hour12:false})
const maxMs=r=>r.replies?.length?Math.max(...r.replies.map(v=>v.ms)):null
const ms=n=>Number.isFinite(n)?n+' ms':'—'
function historyView(){
  const list=logEntries.filter(r=>mode==='all'||(mode==='failed'?!r.ok:mode===r.source))
  const size=10
  if(offset>=list.length)offset=0
  const summary=$('summary')
  summary.replaceChildren()
  make('span',summary,'共 '+list.length+' 条')
  make('span',summary,'成功 '+list.filter(r=>r.ok).length+' 条')
  const delays=list.filter(r=>r.source==='mic'&&r.ok&&Number.isFinite(r.first_ms)).map(r=>r.first_ms).sort((a,b)=>a-b)
  if(delays.length){
    make('span',summary,'语音起播 P95　'+ms(delays[Math.ceil(.95*delays.length)-1]))
    make('span',summary,'超过 3 秒　'+delays.filter(t=>t>3000).length+' / '+delays.length)
  }
  const log=$('history')
  log.replaceChildren()
  const table=make('table',log)
  const header=make('tr',make('thead',table))
  for(const t of ['时间','指令 / 来源','设备反馈','识别','设备','合成','起播','播完'])make('th',header,t)
  const body=make('tbody',table)
  for(const r of list.slice(offset,offset+size)){
    const tr=make('tr',body)
    const stamp=make('td',tr,displayTime(r))
    make('small',stamp,new Date(r.time*1000).toLocaleDateString())
    const cmd=make('td',tr,r.command||r.raw||'空白输入')
    make('small',cmd,r.source==='mic'?(r.match==='homophone'?'同音：'+r.raw:'语音'):'手动')
    const feedback=make('td',tr,r.text,r.ok?'good':'bad')
    if(r.voice)make('small',feedback,r.voice+(r.interrupted?' · 播放中断':''))
    for(const n of [r.asr_ms,maxMs(r),r.tts_ms,r.first_ms,r.total_ms])make('td',tr,ms(n),n>3000?'bad':'')
  }
  if(!list.length)make('p',log,'还没有这类记录。','empty')
  const pages=$('historyPages')
  pages.replaceChildren()
  if(list.length>size){
    const prev=make('button',pages,'‹')
    prev.disabled=!offset
    prev.onclick=()=>{offset-=size;historyView()}
    make('span',pages,(offset/size+1)+' / '+Math.ceil(list.length/size))
    const next=make('button',pages,'›')
    next.disabled=offset+size>=list.length
    next.onclick=()=>{offset+=size;historyView()}
  }
}
async function logs(){
  const seq=++logSeq
  try{
    const data=await api('history')
    if(seq!==logSeq)return
    logEntries=data
    const recent=$('recent')
    recent.replaceChildren()
    if(!data.length)make('p',recent,'执行指令后，这里会显示设备的回复。','empty')
    for(const r of data.slice(0,3)){
      const line=make('div',recent,'','entry')
      make('time',line,displayTime(r))
      make('b',line,r.command||r.raw||'空白输入')
      make('span',line,r.text,r.ok?'':'bad')
      make('small',line,ms(maxMs(r))).title='设备往返'
    }
    historyView()
  }catch(e){error(e)}
}
for(const btn of $('sources').children)btn.onclick=()=>{
  for(const b of $('sources').children)b.classList.toggle('active',b===btn)
  mode=btn.dataset.mode;offset=0;historyView()
}
$('refresh').onclick=logs
/* WORKSPACE */
/* VoiceStage workspace. Shared by the WebView2 app and the local browser. */
const desk=(()=>{
 const icons={
 home:'M3 10 12 2.8 21 10v9a2 2 0 0 1-2 2h-4v-7H9v7H5a2 2 0 0 1-2-2z',
 wave:'M2 10v4m4-8v12m4-15v18m4-13v8m4-11v14m4-9v4',
 mic:'M9 5a3 3 0 1 1 6 0v7a3 3 0 1 1-6 0z M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6',
 library:'M3 4v16M7.6 4v16M12 4v16M16 5l4 14',
 sliders:'M3 7h4m4 0h10M3 17h10m4 0h4 M11 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
 devices:'M11 17H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v1M6 20h5m-3-3v3 M15 10h6a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-6a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1M17.4 18.5h1.2',
 show:'M2 4h20M4 4v11h16V4M12 15v6M8 21l4-3 4 3M9 11l2-2 2 1 3-3',
 history:'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
 gear:'M10 2h4l.6 2.6 2.1 1.2 2.6-.7 2 3.5-1.9 1.9v3l1.9 1.9-2 3.5-2.6-.7-2.1 1.2L14 22h-4l-.6-2.6-2.1-1.2-2.6.7-2-3.5 1.9-1.9v-3L2.7 8.6l2-3.5 2.6.7 2.1-1.2zM15.3 12a3.3 3.3 0 1 1-6.6 0 3.3 3.3 0 1 1 6.6 0',
 question:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 0 1 6 0c0 2.6-3 2.2-3 5M12 17h.01',
 sidebar:'M3 5a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM9 4v16',
 arrow:'M4 12h16m-7-7 7 7-7 7',external:'M6 18 18 6M6 6h12v12',chev:'m9 5 7 7-7 7',back:'m15 5-7 7 7 7',
 play:'M7 4.7a1 1 0 0 1 1.5-.86l11.4 7.3a1 1 0 0 1 0 1.72l-11.4 7.3A1 1 0 0 1 7 19.3Z',
 pause:'M6 5h4v14H6zM14 5h4v14h-4z',stop:'M6 6h12v12H6z',
 download:'M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
 search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5',
 compare:'M3 8h17l-4-4m5 12H4l4 4',
 retry:'M20 11a8 8 0 0 0-14-4L3 10m0-5v5h5m-4 3a8 8 0 0 0 14 4l3-3m0 5v-5h-5',
 qr:'M3 3h6v6H3zM15 3h6v6h-6zM3 15h6v6H3zM15 15h2v2h4m-6 4h2m4-1v1',
 volume:'M4 9h4l5-4v14l-5-4H4zM16 9q3 3 0 6M19 6q6 6 0 12',
 muted:'M4 9h4l5-4v14l-5-4H4zM17 10l5 5m0-5-5 5',close:'M6 6l12 12M6 18 18 6',
 trash:'M3 6h18m-12 0V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
 check:'m4 12 5 5L20 6',edit:'M4 20l4-1L21 6l-3-3L5 16zM15 6l3 3'
 }
 function icon(k){
   return '<svg aria-hidden="true" class="vi" viewBox="0 0 24 24" fill="'+(['play','pause','stop'].includes(k)?'currentColor':'none')+'" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="'+icons[k]+'"/></svg>'
 }
 function swap(b,k,label){
   if(b.dataset.icon!==k){b.dataset.icon=k;b.innerHTML=icon(k)}
   b.title=label;b.setAttribute('aria-label',label)
 }
 function setIcons(root){root.querySelectorAll('[data-icon]').forEach(el=>el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon)))}
 setIcons(document)
 const pages=['home','synth','studio','library','devices','stage','records']
 const ui=document.body
 const $all=q=>[...document.querySelectorAll(q)]
 const blank=(p,t)=>make('p',p,t,'empty')
 let state=null,ready=false,selectedTone='自然',compareKey=null,lastCreated=null,job=null,filter='all',page=0
 let generated=[],sessionDraft='',sample=0
 const samples=['今天，我们用自己的声音做一次实验。','欢迎来到数字语音处理课堂。','请把频率调到七百赫兹，再看一次波形。','下一位同学，请说出今天的暗号。','展示还剩两分钟，记得留时间提问。']
 const isDesktop=!!window.chrome?.webview
 const editors=[]
 function composer(host,id){
   const box=$(host)
   box.innerHTML='<div class="paperInput"><textarea aria-label="合成文本" maxlength="36" placeholder="输入希望用我的音色说出的话…" id="'+id+'"></textarea><div><button class="changeIdea">'+icon('retry')+'换个示例</button><span class="textCount"></span></div></div>'+
   '<div class="composeActions"><div class="toneGroup" role="group" aria-label="语气">'+['自然','轻快','提醒'].map(t=>'<button data-tone="'+t+'">'+t+'</button>').join('')+'</div><button class="goBtn create" title="Ctrl + Enter">'+icon('wave')+'生成语音</button></div><div class="comStatus" aria-live="polite"></div>'
   const entry=$(id)
   editors.push({box,entry})
   entry.oninput=()=>{if(!entry.matches(':disabled'))fillText(entry.value.replace(/[\r\n]+/g,' '))}
   entry.onkeydown=e=>{if(e.ctrlKey&&e.key==='Enter'&&!e.isComposing){e.preventDefault();box.querySelector('.create').click()}}
   box.querySelector('.changeIdea').onclick=()=>{fillText(samples[++sample%samples.length]);entry.focus();entry.select()}
   for(const b of box.querySelectorAll('[data-tone]'))b.onclick=()=>setTone(b.dataset.tone)
   box.querySelector('.create').onclick=()=>job?cancel():create(sessionDraft,selectedTone)
 }
 function fillText(value){
   sessionDraft=value
   for(const {box,entry} of editors){
     if(entry.value!==value)entry.value=value
     box.querySelector('.textCount').textContent=value.length+' / 36'
   }
   if(compareKey&&compareKey.text!==value){compareKey=null;results()}
   try{sessionStorage.voiceDraft=value}catch{}
   buttons()
 }
 function setTone(v){selectedTone=v;$all('[data-tone]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.tone===v));try{sessionStorage.voiceTone=v}catch{}}
 function buttons(){
   for(const {box} of editors){
     const b=box.querySelector('.create')
   const label=job?'取消合成':'生成语音'
     if(b.textContent!==label)b.innerHTML=icon(job?'stop':'wave')+label
     b.disabled=!job&&(!ready||!sessionDraft.trim())
     box.classList.toggle('working',!!job)
     box.querySelector('.comStatus').textContent=job?'正在本机合成…':''
   }
   $('hearVoice').disabled=!ready||!!job&&!job.demo
 }
 composer('homeCompose','quickText');composer('fullCompose','fullText')
 setTone(sessionStorage.voiceTone||'自然');fillText(sessionStorage.voiceDraft??samples[0])
 const bridge=window.chrome?.webview
 const localActions=new Map(Object.entries({
   打开计算器:'calc',打开记事本:'notes',打开课程报告:'report',最大化窗口:'max',还原窗口:'normal',窗口置顶:'pin',取消置顶:'unpin'
 }))
 const scenes=['准备一分钟演讲','准备三分钟演讲','准备五分钟演讲']
 let connected=false,waiting=null,replyAudio=null
 function deviceState(id,up,label){
   const el=$(id)
   el.dataset.up=String(up)
   el.textContent=label
 }
 function assistantInfo(m){
   for(const role of ['pad','phone']){
     const up=!!m?.online.includes(role)
     deviceState(role==='pad'?'pcPad':'pcPhone',up,up?m.states[role]||'已连接':'未连接')
   }
 }
 function notifyPC(text,failed=false){
   $('pcReply').textContent=text
   $('pcReply').dataset.error=String(failed)
 }
 function nativeCall(action){
   if(!connected)throw Error('请用新版声境.exe 打开，浏览器不能控制电脑。')
   return new Promise((resolve,reject)=>{
     const timer=setTimeout(()=>{
       waiting=null
       if(action==='listen')bridge.postMessage('pc:cancel')
       reject(Error('电脑未及时回复，请重试。'))
     },action==='listen'?12000:5000)
     waiting={action,finish(value,failed){
       clearTimeout(timer);waiting=null
       if(failed)reject(Error(value));else resolve(value)
     }}
     bridge.postMessage('pc:'+action)
   })
 }
 if(bridge){
   bridge.addEventListener('message',e=>{
     if(typeof e.data!=='string'||!e.data.startsWith('pc:'))return
     const msg=e.data.slice(3)
     if(msg==='ready'){
       connected=true;$('pcMic').disabled=false
       deviceState('pcStatus',true,'可控制')
       notifyPC('点「说话」后说一句口令，或直接点击上方快捷操作。')
     }else if(waiting){
       if(msg==='listening')notifyPC('正在听，请说一句口令…')
       if(msg.startsWith('error:'))waiting.finish(msg.slice(6),true)
       else if(msg==='ok:'+waiting.action)waiting.finish(msg)
       else if(waiting.action==='listen'&&msg.startsWith('heard:'))waiting.finish(msg.slice(6))
     }
   })
   bridge.postMessage('pc:hello')
 }
 function quietPC(){
   if(replyAudio){replyAudio.pause();URL.revokeObjectURL(replyAudio.src);replyAudio=null}
 }
 $('pcVoice').onchange=quietPC
 async function replyPC(label,text,spoken=text){
   const line=label+' · '+text
   notifyPC(line)
   if(!$('pcVoice').checked||!ready)return
   notifyPC(line+'　正在合成…')
   try{
     const resp=await fetch('/api/audition',{method:'POST',body:JSON.stringify({text:spoken,style:'自然',live:true}),signal:AbortSignal.timeout(12000)})
     if(!resp.ok)throw Error()
     notifyPC(line)
     if(!$('pcVoice').checked)return
     const sound=replyAudio=new Audio(URL.createObjectURL(await resp.blob()))
     sound.onended=()=>{if(sound===replyAudio)quietPC()}
     await sound.play()
   }catch{quietPC();notifyPC(line+'　语音回复暂不可用。')}
 }
 async function runPC(input){
   if(active||busy||job)return notifyPC('请先结束当前操作。',true)
   busy=true;closePlayer();quietPC();stopPlayback()
   $('pcGo').disabled=true
   let progress=''
   try{
     if(input===null){
       notifyPC('正在打开麦克风…')
       input=await nativeCall('listen')
     }
     $('pcInput').value=input
     const name=input.replace(/[\s，。？！,!?]/g,'').replace(/^(请)?(帮我)?/,'').replace(/一下/,'').replace(/[135]/g,n=>({1:'一',3:'三',5:'五'})[n])
     if(name==='现在几点'){
       const now=new Date()
       return await replyPC(name,'现在是'+now.getHours()+'点'+now.getMinutes()+'分。')
     }
     if(localActions.has(name)){
       await nativeCall(localActions.get(name))
       return await replyPC(name,({打开计算器:'已请求打开计算器',打开记事本:'已请求打开记事本',打开课程报告:'已请求打开课程报告',最大化窗口:'声境窗口已最大化',还原窗口:'声境窗口已还原',窗口置顶:'声境窗口已置顶',取消置顶:'已取消窗口置顶'})[name])
     }
     const scene=scenes.indexOf(name)
     const command=cmds.find(c=>c.name===name)
     if(scene<0&&!command)throw Error('未匹配口令，请查看「全部口令」。')
     if(practicing)throw Error('请先在课堂控制退出预演，再操作真机。')
     const send=id=>api('run',{id,mode:'live'})
     if(scene>=0){
       if(!connected)throw Error('三端准备需要新版桌面客户端。')
       const current=await api('info')
       if(!['phone','pad'].every(k=>current.online.includes(k)))throw Error('请先连接 iPhone 和 iPad，未执行准备操作。')
       if(!current.states.phone)throw Error('正在等待手机回传计时状态，请稍后重试。')
       if(/计时中|暂停/.test(current.states.phone))throw Error('计时尚未结束，请先确认并重置计时。')
       const pad=await send(0)
       if(!pad.ok)throw Error(pad.text)
       progress='平板已打开课件。'
       const phone=await send(15+scene)
       if(!phone.ok)throw Error(phone.text)
       progress+='手机已设为'+name.slice(2,5)+'。'
       await nativeCall('max')
       await replyPC(name,progress+'电脑窗口已最大化，等待开始。','课件已打开，'+name.slice(2,5)+'倒计时已就绪。')
     }else{
       const result=await send(command.id)
       if(!result.ok)throw Error(result.text)
       await replyPC(name,result.text,result.spoken||result.text)
     }
   }catch(e){notifyPC(progress+e.message,true)}
   finally{busy=false;$('pcGo').disabled=false;status()}
 }
 $('pcForm').onsubmit=e=>{e.preventDefault();runPC($('pcInput').value)}
 $('pcMic').onclick=()=>waiting?.action==='listen'?bridge.postMessage('pc:cancel'):runPC(null)
 for(const btn of $all('.pcShort button:not(#pcAll)'))btn.onclick=()=>runPC(btn.textContent)
 $('pcClose').onclick=()=>$('pcMenu').close()
 $('pcAll').onclick=()=>{
   const list=$('pcList')
   list.replaceChildren()
   for(const [group,names] of [['本机',[...localActions.keys(),'现在几点']],['三端准备（打开课件并重新设置计时）',scenes],...[...new Set(cmds.map(c=>c.group))].map(g=>[g,cmds.filter(c=>c.group===g).map(c=>c.name)])]){
     make('b',list,group)
     const row=make('div',list)
     for(const name of names)make('button',row,name).onclick=()=>{
       $('pcInput').value=name;$('pcMenu').close();$('pcInput').focus()
     }
   }
   $('pcMenu').showModal()
 }
 function info(m){
   assistantInfo(m)
   state=m
   ready=!!m?.vits
   const live=ready&&modelReady
   $('health').dataset.state=live?'ok':!m?'off':'wait'
   $('healthLabel').textContent=!m?'服务未连接':live?'本地模型就绪':m.speaker==='系统试播'||m.model==='未加载'?'模型未就绪':'正在加载模型'
   $('onlineCount').textContent=(m?.online.length||0)+' / 2 已连接'
   $('asrEngine').textContent=m?.model||'服务未连接'
   $('ttsEngine').textContent=m?.speaker||'服务未连接'
   $('ownModel').textContent=ready?(m.qwenSize?'Qwen3-TTS '+m.qwenSize:'VITS'):'模型未就绪'
   const d=m?.training
   $('engineTrain').hidden=!d
   $('ownTitle').textContent=$('voiceName').textContent=ready?(m.speaker.includes('本人音色')?'项目作者':'当前音色'):'等待模型'
   const seconds=d?Math.floor(d.seconds/60)+' 分 '+String(d.seconds%60).padStart(2,'0')+' 秒':'—'
   $('profileSummary').textContent=d?d.count+' 段录音   ·   '+seconds:ready?m.speaker:'本人音色载入后可试听'
   $('ownCount').textContent=d?d.count+' 段':'—'
   $('ownDuration').textContent=seconds
   $('ownEpoch').textContent=d?'第 '+d.best+' 轮 / 共 '+d.epochs+' 轮':'—'
   for(const role of ['phone','pad']){
     const ok=m?.online.includes(role),node=$('hw'+role)
     const chip=node.querySelector('.deviceBadge')
     chip.textContent=ok?'已连接':'未连接';chip.classList.toggle('on',!!ok)
     node.querySelector('p').textContent=ok&&m.states[role]?m.states[role]:role==='pad'?'同步翻页、信号图和合成字幕':'调整信噪比、提交短句和控制计时'
   }
   $('deviceClock').textContent=m?.states?.phone?.match(/\d\d:\d\d/)?.[0]||'03:00'
   buttons()
 }
 const showTrain=()=>$(state?.training?'training':'engines').showModal()
 for(const id of ['voiceInfo','localProfile','learnMore'])$(id).onclick=showTrain
 $('engineTrain').onclick=()=>{$('engines').close();showTrain()}
 $('engineSettings').onclick=()=>{$('engines').close();$('settings').click()}
 $('health').onclick=()=>{$('engineTrain').hidden=!state?.training;$('engines').showModal()}
 $('manual').onclick=()=>$('guideBook').showModal()
 $('launchPair').onclick=()=>{
   if(!isDesktop)return $('webPair').showModal()
   window.chrome.webview.postMessage('pair')
   error('正在打开公网配对页，请在浏览器中查看。')
 }
 $('useClock').onclick=()=>{
   const t=new Date(),v='现在是'+t.getHours()+'点'+t.getMinutes()+'分'+t.getSeconds()+'秒。'
   fillText(v)
 }
 $('getPair').onclick=()=>{
   const list=recordings().filter(x=>x.kind==='tts'&&x.split==='test'&&!issues[x.key]&&x.text.length<=36)
   if(!list.length)return error('还没有可用于对比的留出录音。')
   const next=list[(list.findIndex(x=>x.key===compareKey?.key)+1)%list.length]
   prepare(next)
 }
 $('resetCompare').onclick=()=>{compareKey=null;results()}
 function prepare(item){
   navigate('synth')
   if(view!=='synth')return
   compareKey=item
   fillText(item.text);setTone(['自然','轻快','提醒'].includes(item.style)?item.style:'自然')
   results()
 }
 function recordings(){
   return lines.filter(r=>saved[r.key]).map(r=>({...r,duration:saved[r.key],stamp:modified[r.key]||0,src:'/api/clip/'+r.key}))
 }
 function byDate(){return [...generated,...recordings().reverse()].sort((a,b)=>b.stamp-a.stamp)}
 function results(){
   const box=$('results')
   box.replaceChildren()
   $('resetCompare').hidden=!compareKey
   $('getPair').innerHTML=icon('compare')+(compareKey?'换一句录音对比':'用我的录音做同句对比')
   if(compareKey)soundRow(box,compareKey)
   const has=lastCreated&&(!compareKey||compareKey.text===lastCreated.text)
   if(has){
     soundRow(box,lastCreated)
     $('traceNote').textContent=lastCreated.detail
   }else{
     blank(box,compareKey?'点击生成语音，即可对比同一句话的原声和合成效果。':'生成后，可以在这里试听、查看合成用时并下载。')
     $('traceNote').textContent=''
   }
 }

 /* Audio library. Keep the original dataset read-only. Store at most thirty local outputs. */
 const db=new Promise(resolve=>{
   try{
     const req=indexedDB.open('VoiceStageLibrary',1)
     req.onupgradeneeded=()=>req.result.createObjectStore('audio',{keyPath:'key'})
     req.onsuccess=()=>resolve(req.result)
     req.onerror=req.onblocked=()=>resolve(null)
   }catch{resolve(null)}
 })
 async function transaction(mode,fn){
   const link=await db
   if(!link)throw Error()
   const tx=link.transaction('audio',mode)
   return new Promise((ok,no)=>{
     const result=fn(tx.objectStore('audio'))
     tx.oncomplete=()=>ok(result?.result)
     tx.onabort=tx.onerror=no
   })
 }
 function storageWarning(){$('storageHint').textContent='当前无法持久保存，请在关闭窗口前下载想保留的音频。'}
 const init=transaction('readonly',table=>table.getAll()).then(rows=>{
   generated=rows.sort((a,b)=>b.stamp-a.stamp).slice(0,30)
   lastCreated=generated[0];refreshLibrary()
 }).catch(storageWarning)
 async function storeEntry(item){
   await init
   generated.unshift(item)
   const old=generated.splice(30)
   try{
     await transaction('readwrite',t=>{t.put(item);for(const row of old)t.delete(row.key)})
   }catch{storageWarning();error('音频仅保留到关窗前，请及时下载。')}
   lastCreated=item
   refreshLibrary()
 }
 async function remove(item){
   if(item.kind!=='generated'||!confirm('移除这条合成音频？已下载的文件会保留。'))return
   try{await transaction('readwrite',t=>t.delete(item.key))}catch{storageWarning()}
   if(current?.key===item.key)closePlayer()
   generated=generated.filter(r=>r.key!==item.key)
   if(lastCreated?.key===item.key)lastCreated=generated[0]
   refreshLibrary()
 }
 function measure(buffer){
   const view=new DataView(buffer)
   let p=12
   while(p+8<=buffer.byteLength&&view.getUint32(p)!==0x64617461){
     const size=view.getUint32(p+4,true)
     p+=8+size+(size%2)
   }
   if(p+8>buffer.byteLength)throw Error('这段音频的格式无法预览。')
   const data=new Int16Array(buffer,p+8,Math.floor(view.getUint32(p+4,true)/2))
   const bins=Array(76).fill(0)
   for(let i=0;i<data.length;i++){
     const k=Math.floor(i*bins.length/data.length)
     bins[k]=Math.max(bins[k],Math.abs(data[i]))
   }
   return {duration:data.length/view.getUint32(24,true),bins}
 }
 const waveformCache=new Map()
 function miniWave(canvas,values){
   const ctx=canvas.getContext('2d'),m=Math.max(1,...values)
   ctx.clearRect(0,0,456,84)
   const fill=cProgress(canvas)
   values.forEach((n,i)=>{
     ctx.fillStyle=i<values.length*fill?'#475af0':'#98a8cc'
     const height=4+Math.pow(n/m,.64)*76
     ctx.fillRect(6*i,42-height/2,3.7,height)
   })
 }
 function cProgress(canvas){
   return canvas.closest('.soundRow')?.dataset.key===current?.key&&sound.duration?sound.currentTime/sound.duration:0
 }
 async function preview(canvas,item){
   if(item.bins){canvas.bins=item.bins;return miniWave(canvas,item.bins)}
   const key=item.key+':'+item.duration+':'+item.stamp
   if(!waveformCache.has(key)){
     if(waveformCache.size>100)waveformCache.delete(waveformCache.keys().next().value)
     waveformCache.set(key,fetch(item.src).then(r=>r.arrayBuffer()).then(b=>measure(b).bins))
   }
   try{const bins=await waveformCache.get(key);canvas.bins=bins;if(canvas.isConnected)miniWave(canvas,bins)}catch{waveformCache.delete(key)}
 }
 function kindName(item){return item.kind==='generated'?'合成音频':item.kind==='tts'?'本人录音':'指令录音'}
 function duration(sec){return Math.floor(sec/60)+':'+String(Math.floor(sec%60)).padStart(2,'0')}
 function downloadName(item){return '声境-'+item.text.slice(0,16).replace(/[^\u4e00-\u9fa5a-zA-Z0-9]/g,'')+'-'+item.key+'.wav'}
 function soundRow(container,item,extra=false){
   const row=make('div',container,'','soundRow')
   row.dataset.key=item.key
   const play=make('button',row,'','rowPlay')
   swap(play,'play','播放 '+item.text)
   play.onclick=()=>playItem(item)
   const title=make('div',row,'','soundName')
   make('b',title,item.text).title=item.text
   const meta=item.stamp?new Date(item.stamp).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}):'编号 '+item.key
   make('small',title,item.style+'   ·   '+meta)
   const type=make('span',row,kindName(item),'typeTag '+item.kind)
   type.title=item.detail||item.text
   const wave=make('canvas',row)
   wave.width=456;wave.height=84;wave.setAttribute('aria-hidden','true')
   wave.title='点击波形从这里播放'
   wave.onclick=e=>{
     const position=e.offsetX/wave.getBoundingClientRect().width
     if(current?.key!==item.key||sound.paused)playItem(item)
     sound.currentTime=position*item.duration
   }
   preview(wave,item)
   make('time',row,item.duration.toFixed(2)+' s')
   const tools=make('div',row,'','rowTools')
   if(extra){
     const edit=make('button',tools)
     swap(edit,'edit',item.kind==='generated'?'再次编辑':'同句合成对比')
     edit.onclick=()=>item.kind==='generated'?(navigate('synth'),compareKey=null,fillText(item.text),setTone(item.style),results()):prepare(item)
   }
   const save=make('button',tools)
   swap(save,'download','下载 WAV')
   save.onclick=()=>{
     const a=document.createElement('a')
     a.href=item.src||URL.createObjectURL(item.blob)
     a.download=downloadName(item);a.click()
     if(item.blob)setTimeout(()=>URL.revokeObjectURL(a.href),30000)
   }
   if(extra&&item.kind==='generated'){
     const trash=make('button',tools)
     swap(trash,'trash','移除合成记录')
     trash.onclick=()=>remove(item)
   }
 }
 function listLibrary(){
   const q=$('findClip').value.trim().toLowerCase()
   const rows=byDate().filter(r=>(filter==='all'||filter===r.kind)&&[r.text,r.style,r.key].join(' ').toLowerCase().includes(q))
   const size=Math.max(4,Math.min(12,Math.floor((innerHeight-300)/(innerHeight<=780?66:75))))
   const length=Math.max(1,Math.ceil(rows.length/size))
   page=Math.min(page,length-1)
   $('allRows').replaceChildren()
   rows.slice(page*size,page*size+size).forEach(r=>soundRow($('allRows'),r,true))
   if(!rows.length)blank($('allRows'),q?'没有找到匹配的音频。':'这个分类还没有音频。')
   $('libTotal').textContent='共 '+rows.length+' 条音频'
   $('libPage').textContent=(page+1)+' / '+length
   $('libPrev').disabled=page===0;$('libNext').disabled=page===length-1
   $all('[data-filter]').forEach(b=>b.classList.toggle('selected',b.dataset.filter===filter))
   syncTransport()
 }
 $('findClip').oninput=()=>{page=0;listLibrary()}
 $('libPrev').onclick=()=>{page--;listLibrary()}
 $('libNext').onclick=()=>{page++;listLibrary()}
 for(const b of $all('[data-filter]'))b.onclick=()=>{page=0;filter=b.dataset.filter;listLibrary()}
 $('allGenerated').onclick=()=>{page=0;filter='generated';$('findClip').value='';navigate('library')}
 function refreshLibrary(){
   if(view==='home'){
     const node=$('recents')
     node.replaceChildren()
     const items=byDate().slice(0,3)
     $('recentHeading').textContent=items.some(item=>item.stamp)?'最近音频':'音频速览'
     if(!items.length)blank(node,'录音或合成后可以在这里试听。')
     items.forEach(r=>soundRow(node,r))
   }
   if(view==='library')listLibrary()
   if(view==='synth'){
     results()
     const list=$('generatedRows')
     list.replaceChildren()
     const previous=generated.filter(x=>x!==lastCreated||compareKey&&x.text!==compareKey.text).slice(0,4)
     $('previousTitle').hidden=list.hidden=!previous.length
     previous.forEach(r=>soundRow(list,r,true))
   }
   syncTransport()
 }
 /* Playback and synthesis share one transport. */
 let current=null,srcURL=''
 const sound=new Audio()
 function syncTransport(){
   $all('.soundRow').forEach(row=>{
     const on=row.dataset.key===current?.key&&!sound.paused
    const wave=row.querySelector('canvas')
    if(wave?.bins)miniWave(wave,wave.bins)
     row.classList.toggle('audible',on)
     swap(row.querySelector('.rowPlay'),on?'pause':'play',(on?'暂停 ':'播放 ')+row.querySelector('b').textContent)
   })
   swap($('toggleSound'),sound.paused?'play':'pause',sound.paused?'播放':'暂停')
   const voicing=current?.demo&&!sound.paused
   swap($('hearVoice'),voicing?'pause':job?.demo?'stop':'play',voicing?'暂停试听':job?.demo?'停止合成':'试听个人音色')
 }
 function closePlayer(){
   sound.pause()
   sound.removeAttribute('src');sound.load()
   if(srcURL)URL.revokeObjectURL(srcURL)
   srcURL='';current=null;$('transport').hidden=true;ui.classList.remove('hasAudio')
   syncTransport()
 }
 function playItem(item){
   if(!item)return
   if(job)cancel()
   clearTimeout(autoTimer);$('listen').pause();stopPlayback()
   if(item.key!==current?.key||item.stamp!==current.stamp){
     closePlayer();current=item
     if(item.blob)srcURL=URL.createObjectURL(item.blob)
     sound.src=item.src||srcURL
     $('songName').textContent=item.text
     $('songMeta').textContent=kindName(item)+' · '+item.style
     $('duration').textContent=duration(item.duration)
     $('exportSound').download=downloadName(item)
     $('exportSound').href=sound.src
     $('transport').hidden=false;ui.classList.add('hasAudio')
   }else if(!sound.paused){sound.pause();return}
   sound.play().catch(e=>{if(e.name!=='AbortError')error('音频无法播放，请检查扬声器。')})
 }
 sound.onplay=sound.onpause=sound.onended=syncTransport
 sound.ontimeupdate=()=>{
   for(const wave of $all('.soundRow.audible canvas'))if(wave.bins)miniWave(wave,wave.bins)
   const n=sound.duration?Math.round(sound.currentTime/sound.duration*1000):0
   $('scrub').value=n;$('scrub').style.setProperty('--done',n/10+'%')
   $('playhead').textContent=duration(sound.currentTime||0)
 }
 $('scrub').oninput=e=>{if(sound.duration)sound.currentTime=sound.duration*Number(e.target.value)/1000}
 $('toggleSound').onclick=()=>playItem(current)
 $('dismissSound').onclick=closePlayer
 $('gain').oninput=e=>{sound.volume=e.target.value/100;sound.muted=false}
 $('volumeButton').onclick=()=>{if(!sound.volume){sound.volume=1;sound.muted=false}else sound.muted=!sound.muted}
 sound.onvolumechange=()=>{
   const off=sound.muted||!sound.volume
   swap($('volumeButton'),off?'muted':'volume',off?'开启声音':'静音')
   $('gain').value=off?0:sound.volume*100
   $('gain').style.setProperty('--done',$('gain').value+'%')
 }
 function cancel(){
   job?.abort();job=null
   buttons();syncTransport()
 }
 async function create(text,style,demo=false){
   if(!text.trim()||job||!ready||active||busy)return
   closePlayer()
   const token=job=new AbortController()
   job.demo=demo
   buttons();syncTransport()
   try{
     const resp=await fetch('/api/audition',{method:'POST',body:JSON.stringify({text:text.trim(),style,live:true}),signal:token.signal})
     if(!resp.ok)throw Error(resp.status===400?await resp.text():'合成服务暂时不可用，请稍后再试。')
     const blob=await resp.blob(),metrics=measure(await blob.arrayBuffer())
     if(job!==token)return
     const match=resp.headers.get('X-Training-Match')
     const durationMs=Number(resp.headers.get('X-Render-Ms'))
     const details=[voiceLabel,match==='yes'?'训练集中包含同句':match==='no'?'训练集未匹配到整句':'',durationMs?'合成用时 '+(durationMs/1000).toFixed(2)+' 秒':''].filter(Boolean).join('　·　')
     const item={...metrics,text:text.trim(),style,kind:'generated',key:'vs'+Date.now(),stamp:Date.now(),blob,detail:details,demo}
     if(!demo)await storeEntry(item)
     if(job===token){job=null;playItem(item)}
   }catch(e){if(!token.signal.aborted)error(e)}
   finally{if(job===token)job=null;buttons();syncTransport()}
 }
 $('hearVoice').onclick=()=>{
   if(job)return cancel()
   if(current?.demo)return playItem(current)
   create('你好，这是我用自己的声音训练的音色。','自然',true)
 }


 /* Draw the voice identity artwork from intersecting translucent filaments. */
 function paint(canvas){
   const c=canvas.getContext('2d'),w=canvas.width,h=canvas.height
   c.save();c.scale(w/1060,h/840)
   const glow=(x,y,r,color)=>{
     const g=c.createRadialGradient(x,y,0,x,y,r)
     g.addColorStop(0,color);g.addColorStop(1,'rgba(44,49,185,0)')
     c.fillStyle=g;c.fillRect(0,0,1060,840)
   }
   glow(690,330,610,'rgba(72,57,231,.5)')
   glow(190,535,480,'rgba(45,93,239,.38)')
   glow(1030,510,570,'rgba(160,63,247,.22)')
   c.globalCompositeOperation='lighter'
   const gradient=c.createLinearGradient(0,0,1060,0)
   ;['#4349df','#346fff','#6ad7ff','#8ba2ff','#8064ff','#e79cff','#8c6fff'].forEach((v,i)=>gradient.addColorStop(i/6,v))
   c.strokeStyle=gradient
   for(let band=0;band<3;band++){
     for(let i=0;i<=100;i++){
       const u=i/100,t=u*2-1
       c.globalAlpha=(.095+.29*Math.pow(Math.abs(t),8))*(band===1?.8:1)
       c.lineWidth=i%7===0?1.85:1.35
       c.beginPath()
       for(let j=0;j<=300;j++){
         const x=j/300
         const f=(a,b)=>Math.exp(-((x-a)**2)/b)
         const phase=x*7.5-1.8+band*1.3
         const amp=168*f(.55,.19)
         let y=402-102*f(.72,.064)+62*f(.26,.035)
         if(!band)y+=amp*(Math.sin(phase+u*2.32)*.68+t*.56*Math.sin(x*10.3+.4))
         else if(band===1)y+=amp*(.67*Math.cos(phase+u*1.93)-t*.65*Math.cos(x*9.7-1.1))+22
         else y+=amp*(.57*Math.sin(x*11+u*2.7-.8)+.4*t)+30
         c.lineTo(x*1060,y)
       }
       c.stroke()
     }
   }
   c.restore()
 }
 $all('.flowArt').forEach(paint)
 function closeMenu(){ui.classList.remove('menuOpen');$('railMask').hidden=true}
 $('railMask').onclick=closeMenu
 $('toggleRail').onclick=()=>{
   if(innerWidth<=820){ui.classList.toggle('menuOpen');$('railMask').hidden=!ui.classList.contains('menuOpen')}
   else ui.classList.toggle('compact')
 }
 document.addEventListener('keydown',e=>{
   if(e.key==='Escape')closeMenu()
   if(e.altKey&&e.key==='ArrowLeft'&&view!=='home'&&!document.querySelector('dialog[open]')){e.preventDefault();navigate('home')}
 })
 for(const el of $all('[data-view]'))el.onclick=()=>{
   if(el.dataset.view==='library'){page=0;filter='all';$('findClip').value=''}
   navigate(el.dataset.view)
 }
 for(const el of $all('.showLink,#openShow'))el.onclick=e=>{
   if(active||busy){e.preventDefault();error('请先结束当前录音或操作。');return}
   cancel();closePlayer();stopPlayback();$('listen').pause()
 }
 function enter(name){
   quietPC()
   closeMenu()
   if(job&&!['home','synth'].includes(name))cancel()
   if(!['synth','library','home'].includes(name))closePlayer()
   ui.dataset.route=name
   $('topTitle').textContent=$(name+'Tab').textContent
   for(const id of pages){
     const b=$(id+'Tab')
     b.title=b.textContent
     if(name===id)b.setAttribute('aria-current','page')
     else b.removeAttribute('aria-current')
   }
   if(name==='devices')status()
   if(name==='home'||name==='library'||name==='synth')refreshLibrary()
 }
 window.addEventListener('pagehide',()=>{cancel();closePlayer()})
 return {enter,info,pages,refreshLibrary,stop:()=>{cancel();closePlayer()}}
})()
/* /WORKSPACE */
function navigate(name){
  if(active||busy){error('请先结束当前操作。');return}
  clearTimeout(autoTimer)
  $('listen').pause()
  stopPlayback()
  view=name
  for(const id of desk.pages){
    $(id).hidden=id!==view
    $(id+'Tab').classList.toggle('active',id===view)
  }
  window.history.replaceState(null,'',name==='stage'&&practicing?'#practice':'#'+name)
  desk.enter(view)
  document.title='声境 · '+$(name+'Tab').textContent
  if(view==='records')logs()
  window.scrollTo(0,0)
}
for(const id of desk.pages)$(id+'Tab').onclick=()=>navigate(id)
window.addEventListener('hashchange',()=>{
  if(!cmds.length||active||busy)return
  const to=location.hash
  if(to==='#voice'&&!clip&&!document.querySelector('dialog[open]')){$('settings').click();return}
  if(to==='#pilot'){navigate('studio');if(!clip)pilotStart()}
  else if(desk.pages.includes(to.slice(1))&&to!=='#stage')navigate(to.slice(1))
  else if(!to)navigate('home')
  else{navigate('stage');practice(to==='#practice'||to==='#live');if(to==='#live')openDemo()}
})
$('viewAll').onclick=()=>navigate('records')
$('mic').onclick=()=>record()
window.onkeydown=e=>{
  if(document.querySelector('dialog[open]'))return
  if(e.key==='Escape'){
    clearTimeout(autoTimer)
    $('continuous').checked=false
    if(!active&&!busy&&view==='studio'&&!clip)$('tip').textContent='连续录音已关闭。'
    return
  }
  if(e.target.matches('select,audio,input:not([type=checkbox]),textarea')||e.altKey||e.metaKey||e.ctrlKey)return
  if(!['stage','studio'].includes(view))return
  if(e.code==='Space'||(view==='studio'&&['Enter','KeyP'].includes(e.code))){
    e.preventDefault()
    if(e.repeat)return
    if(e.code==='Space')record(view==='studio'&&trial)
    else if(e.code==='KeyP')$('play').click()
    else $('save').click()
  }
}
window.onbeforeunload=e=>{if(active){e.preventDefault();e.returnValue=true}}
$('retry').onclick=status
async function monitor(){await status();setTimeout(monitor,1800)}
monitor()
logs()
api('clips').then(async data=>{
  cmds=data.commands
  for(const group of new Set(cmds.map(v=>v.group))){
    const box=make('div',$('buttons'),'','group')
    make('span',box,group)
    for(const c of cmds.filter(v=>v.group===group))make('button',box,c.name).onclick=()=>execute(c.id)
  }
  await initStudio(data)
  const requested=location.hash
  const route=requested.slice(1)
  const destination=desk.pages.includes(route)?route:route==='pilot'?'studio':['live','practice','voice'].includes(route)?'stage':'home'
  navigate(destination)
  if(requested==='#voice'&&!clip&&!document.querySelector('dialog[open]'))$('settings').click()
  if(['#practice','#live'].includes(requested))practice(true)
  if(requested==='#live')openDemo()
}).catch(error)
