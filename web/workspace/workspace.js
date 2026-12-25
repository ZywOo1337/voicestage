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
 @assistant.js@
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
