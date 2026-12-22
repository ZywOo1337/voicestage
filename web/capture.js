// 麦克风只在按下录音时占用。Windows Edge 在 AudioContext 内重采样到 16 kHz。
const $ = id => document.getElementById(id)
function make(tag, parent, text = '', cls = '') {
  const node = document.createElement(tag)
  node.textContent = text
  node.className = cls
  parent.appendChild(node)
  return node
}
let errTimeout
function error(e) {
  $('error').textContent = e.message || String(e)
  clearTimeout(errTimeout)
  errTimeout = setTimeout(() => $('error').textContent = '', 5500)
}
async function api(path, body) {
  const options = body === undefined ? {} : {method:'POST', body:body instanceof Blob ? body : JSON.stringify(body)}
  const response = await fetch('/api/'+path, options)
  if (!response.ok) throw Error(response.status >= 500 && response.status !== 503 ? '服务异常，请检查声台运行窗口。' : await response.text())
  return response.json()
}

function wav(x) {
  const buf = new ArrayBuffer(44+x.length*2), v = new DataView(buf)
  for (const [off, s] of [[0,'RIFF'],[8,'WAVEfmt '],[36,'data']]) {
    for (let i=0; i<s.length; i++) v.setUint8(off+i,s.charCodeAt(i))
  }
  for (const [pos,n] of [[4,buf.byteLength-8],[16,16],[24,16000],[28,32000],[40,x.length*2]]) v.setUint32(pos,n,true)
  for (const [pos,n] of [[20,1],[22,1],[32,2],[34,16]]) v.setUint16(pos,n,true)
  x.forEach((sample,i) => v.setInt16(44+2*i,Math.max(-32768,Math.min(32767,sample*32767)),true))
  return new Blob([buf],{type:'audio/wav'})
}
function timeLabel(seconds) {
  return '00:'+seconds.toFixed(1).padStart(4,'0')
}
function plot(canvas, samples = [], live = false, position = 0) {
  const w = canvas.width = 1400, h = canvas.height = 210, ctx = canvas.getContext('2d')
  ctx.fillStyle = '#acc5ee'
  ctx.fillRect(0,h/2,w,2)
  const size = live ? Math.max(32000, samples.length) : samples.length
  if (!size) return
  for (let i=0; i<w; i+=3) {
    let peak = 0
    for (let j=Math.floor(i/w*size); j < Math.min((i+3)/w*size,samples.length); j++) peak=Math.max(peak,Math.abs(samples[j]))
    if (!peak) continue
    const height = h*.46*Math.sqrt(peak)
    ctx.fillStyle = peak > .994 ? '#ba4825' : i < position*w ? '#829cc4' : '#2766d8'
    ctx.fillRect(i,h/2-height,2,2*height)
  }
  if (position > 0) {
    ctx.fillStyle='#bd492c'
    ctx.fillRect(position*w,0,3,h)
  }
}
async function devices(request = false) {
  const picker = $('input')
  if (!navigator.mediaDevices) throw Error('请在电脑浏览器用 127.0.0.1 打开声台。')
  if (request) {
    const stream = await navigator.mediaDevices.getUserMedia({audio:true})
    stream.getTracks().forEach(t=>t.stop())
  }
  const list = await navigator.mediaDevices.enumerateDevices()
  picker.length=1
  for (const d of list) {
    if (d.kind==='audioinput' && d.deviceId && d.deviceId!=='default') picker.add(new Option(d.label || '麦克风 '+picker.length,d.deviceId))
  }
  picker.value=localStorage.inputId || ''
  if (!picker.value) picker.selectedIndex=0
}
$('input').onchange=()=>localStorage.inputId=$('input').value
$('permit').onclick=()=>devices(true).catch(()=>$('permit').textContent='请在浏览器中允许麦克风后重试')
$('autoStop').checked=localStorage.autoStop==='1'
$('autoStop').onchange=()=>localStorage.autoStop=$('autoStop').checked?'1':'0'
devices().catch(()=>{})

let active=null, busy=false
const microphone='<svg viewBox="0 0 24 24"><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/></svg>'
const micIdle=()=>{$('mic').innerHTML=microphone+'开始说话'}
micIdle()
plot($('wave'))
plot($('meter'))
async function record(test=false) {
  if (busy || document.querySelector('dialog[open]')) return
  if (active) return stopRecording()
  const studio=view==='studio'
  if (!['studio','stage'].includes(view)||(studio&&!row)) return
  if (!studio && !modelReady) return error('识别模型还没就绪，加载时也可以直接点击指令。')
  if (studio && test && clip) return error('请先处理未保存的录音。')
  const button=studio?$('rec'):$('mic'), canvas=studio?$('meter'):$('wave')
  const state=studio?$('inputState'):$('micState'), clock=studio?$('elapsed'):$('clock')
  let stream,ctx
  busy=true
  clearTimeout(autoTimer)
  try {
    stopPlayback()
    $('listen').pause()
    button.textContent='打开麦克风…'
    const id=$('input').value
    ctx=new AudioContext({sampleRate:16000})
    await ctx.resume()
    if (ctx.sampleRate!==16000) throw Error('请改用电脑 Edge 或 Chrome 录音。')
    await ctx.audioWorklet.addModule('/worklet.js')
    const node=new AudioWorkletNode(ctx,'input-blocks')
    stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,deviceId:id?{exact:id}:undefined,
      noiseSuppression:false,autoGainControl:false,echoCancellation:false}})
    const source=ctx.createMediaStreamSource(stream)
    const data=new Float32Array(15*16000)
    let length=0,lastDraw=0,heard=0,lastSound=0
    active={studio,test,stream,ctx,node,button,canvas,state,clock,snapshot:()=>data.slice(0,length),
      timer:setTimeout(stopRecording,14800)}
    if(studio){
      $('tip').textContent=test?'试音不会保存。读完一句后按空格结束。':'读完后，按空格结束。'
    $('play').disabled=$('save').disabled=true
    if(test)$('testMic').textContent='停止试音'
      $('cancel').hidden=true
      $('level').textContent=''
      $('tip').className=''
    }else{
      $('result').textContent='请说一条指令'
      $('feedback').textContent=$('autoStop').checked?'说完后稍停，或按空格结束。':'说完后再按一次空格。'
    }
    state.textContent=test?'试音中':'录音中'
    state.className='dot hot'
    button.textContent='停止录音'
    button.classList.add('live')
    node.port.onmessage=({data:x})=>{
      if(active?.node!==node) return
      if (length+x.length>data.length) return stopRecording()
      data.set(x,length)
      length+=x.length
      let peak=0
      for(const v of x) peak=Math.max(peak,Math.abs(v))
      if(peak>.038){heard+=x.length;lastSound=length}
      if(!studio && $('autoStop').checked && heard>=1400 && length-lastSound>=8800) return stopRecording()
      if(length-lastDraw>1200){
        plot(canvas,data.subarray(0,length),true)
        lastDraw=length
        clock.textContent=timeLabel(length/16000)
        if(studio) $('level').textContent=peak>.99?'音量过高':Math.round(20*Math.log10(Math.max(.0001,peak)))+' dBFS'
      }
    }
    stream.getAudioTracks()[0].onended=()=>{if(active?.node===node){error('麦克风已断开。');stopRecording()}}
    source.connect(node)
    node.connect(ctx.destination)
  }catch(e){
    stream?.getTracks().forEach(t=>t.stop())
    ctx?.close()
    if(studio) button.textContent='开始录音'
    else micIdle()
    error(e.name==='NotAllowedError'?'未获得麦克风权限。请在地址栏允许此网站使用麦克风。':'打开麦克风失败，请检查「声音设置」。'+e.message)
  }finally{busy=false}
}
async function stopRecording() {
  if (!active) return
  const stop=performance.now()
  const {studio,test,stream,node,ctx,button,canvas,state,clock,snapshot,timer}=active
  active=null
  clearTimeout(timer)
  node.port.onmessage=null
  node.disconnect()
  stream.getTracks().forEach(t=>t.stop())
  ctx.close()
  button.classList.remove('live')
  if(studio) button.textContent='重新录制'
  else micIdle()
  state.className='dot'
  state.textContent=studio?'已停止':'待机'
  const samples=snapshot()
  plot(canvas,samples)
  clock.textContent=timeLabel(samples.length/16000)
  if(samples.length<4800){
    if(studio) { $('tip').textContent='这段太短了，请再录一次。';updateControls() }
    else $('feedback').textContent='请至少录制 0.3 秒。'
    return
  }
  const blob=wav(samples)
  busy=true
  try {
    if(studio) await review(blob,test)
    else {
      $('feedback').textContent='正在识别…'
      const res=await api(practicing?'asr?practice=1':'asr',blob)
      if(res.id>=0){
        busy=false
        await execute(res.id,stop,res)
      }else{
        $('result').textContent=res.text||'没听清，请再说一次'
        $('feedback').textContent='没有匹配到指令，未执行。'
        await logs()
      }
    }
  }catch(e){
    error(e)
    if(studio) updateControls()
    else $('feedback').textContent='语音识别未完成。'
  }finally{busy=false}
}
