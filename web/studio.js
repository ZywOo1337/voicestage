let lines=[],saved={},issues={},modified={},kind='asr',row=null,clip=null,trial=false,blocked=false
let autoTimer=null, page=0, listenData=null, clipSeq=0
const pageSize=9
const splits={train:'训练集',val:'验证集',test:'测试集'}
const draftKey='voicestage_pending'
const filtered=()=>lines.filter(r=>r.kind===kind)
let pilot=false
// 每种语气各取一条训练和一条验证。使用本来的编号，不另外复制或挪动测试集。
function pilotRows(){
  const selected=new Map()
  for(const l of lines){
    if(l.kind!=='tts'||l.split==='test')continue
    const group=l.split+'/'+l.style
    if(!selected.has(group))selected.set(group,l)
  }
  return [...selected.values()]
}
function pilotMode(on){
  pilot=on
  localStorage.sixSentences=on?'1':'0'
  $('studio').classList.toggle('pilotMode',on)
  $('pilotInfo').hidden=!on
  $('pilot').hidden=on
}
function pilotStart(){
  if(!lines.length||!canLeave())return
  kind='tts'
  resetFilters()
  pilotMode(true)
  const group=pilotRows()
  pick(group.find(r=>!saved[r.key])||group[0])
}
$('pilot').onclick=pilotStart
$('leavePilot').onclick=()=>changeTrack('tts')
$('readiness').onclick=()=>{
  if(active||busy||!lines.length)return
  clearTimeout(autoTimer)
  $('listen').pause()
  const body=$('progressBody')
  body.replaceChildren()
  for(const k of ['asr','tts']){
    const set=lines.filter(r=>r.kind===k)
    const missing=set.filter(r=>!saved[r.key]&&r.split!=='test').length
    make('h3',body,k==='asr'?'指令识别':'本人音色')
    const group=make('div',body,'','splitRow')
    for(const [key,label] of Object.entries(splits)){
      const each=set.filter(r=>r.split===key)
      const count=each.filter(r=>saved[r.key]).length
      const btn=make('button',group)
      make('span',btn,label)
      make('b',btn,count+' / '+each.length)
      const track=make('progress',btn)
      track.value=count
      track.max=each.length
      btn.onclick=()=>{
        if(!canLeave())return
        $('progressDialog').close()
        pilotMode(false)
        kind=k
        resetFilters()
        pick(each.find(r=>!saved[r.key])||each[0])
      }
    }
    const done=pilotRows().filter(r=>saved[r.key]).length
    make('p',body,(missing?'训练与验证还差 '+missing+' 条。':'训练和验证已录齐。')+
      (k==='tts'?(done===6?'六句试录已齐，可以先试训。':'六句试录已完成 '+done+' 条。'):'第 9、10 轮保留给最终测试。'))
  }
  $('progressDialog').showModal()
}

function resetFilters(){
  $('batch').replaceChildren(new Option(kind==='asr'?'全部轮次':'全部语气',''))
  for(const style of new Set(filtered().map(r=>r.style))) $('batch').add(new Option(style,style))
  $('filter').value='all'
}
function subset(){
  if(pilot)return pilotRows()
  const batch=$('batch').value,status=$('filter').value
  return filtered().filter(r=>(!batch||r.style===batch) && (status==='all'||(status==='review'?issues[r.key]:
           status==='todo'?!saved[r.key]:saved[r.key])))
}
function nextRow(){
  const pool=subset()
  const i=pool.indexOf(row)
  return [...pool.slice(i+1),...pool.slice(0,i+1)].find(r=>!saved[r.key])
}
function times(n){return Math.floor(n/60)+' 分 '+String(Math.floor(n%60)).padStart(2,'0')+' 秒'}
function queue(follow=false){
  const all=filtered(),count=all.filter(l=>saved[l.key]).length
  $('trackCount').textContent=count+' / '+all.length
  $('tray').max=all.length
  $('tray').value=count
  $('total').textContent='共录 '+times(Object.values(saved).reduce((a,b)=>a+b,0))
  $('reviewCount').textContent='本类需复听 '+all.filter(l=>issues[l.key]).length+' 条'
  $('number').max=all.length
  const pool=subset(),pages=Math.max(1,Math.ceil(pool.length/pageSize))
  if(pilot){
    const n=pool.filter(r=>saved[r.key]).length
    $('pilotText').textContent=n===pool.length?'试录已完成。可在「训练与测试」中选 2 试训，正式训练还需更多语料。':
      '六句试录　'+n+' / '+pool.length+'　按提示变换语气，保存后自动跳转。录音会保留在原清单中。'
    $('trackCount').textContent=n+' / '+pool.length
    $('tray').max=pool.length
    $('tray').value=n
  }
  if(follow && pool.includes(row)) page=Math.floor(pool.indexOf(row)/pageSize)
  page=Math.max(0,Math.min(pages-1,page))
  $('pages').replaceChildren()
  const prev=make('button',$('pages'),'‹')
  prev.title='上一组'
  prev.disabled=!page
  prev.onclick=()=>{page--;queue()}
  make('span',$('pages'),(page+1)+' / '+pages)
  const next=make('button',$('pages'),'›')
  next.title='下一组'
  next.disabled=page>=pages-1
  next.onclick=()=>{page++;queue()}
  const list=$('list')
  list.replaceChildren()
  if(!pool.length) make('p',list,'没有符合条件的句子。','empty')
  for(const r of pool.slice(page*pageSize,page*pageSize+pageSize)){
    const button=make('button',list)
    button.title=[r.style,splits[r.split],r.text,...issues[r.key]||[]].join(' · ')
    button.classList.toggle('selected',r===row)
    button.classList.toggle('done',!!saved[r.key])
    button.classList.toggle('review',!!issues[r.key])
    make('small',button,String(all.indexOf(r)+1).padStart(3,'0'))
    make('span',button,r.text)
    if(saved[r.key]) make('small',button,saved[r.key].toFixed(1)+'s')
    button.onclick=()=>{if(canLeave()) pick(r)}
  }
}
function canLeave(){
  if(busy||active) return false
  clearTimeout(autoTimer)
  if(clip&&!trial){
    if(!confirm('当前录音还没保存，确定放弃吗？'))return false
    localStorage.removeItem(draftKey)
  }
  clip=null
  $('listen').pause()
  return true
}
function updateControls(){
  $('play').disabled=!clip&&!saved[row.key]
  $('save').disabled=!clip||blocked||trial
  $('save').textContent=saved[row.key]?'保存重录':'保存并继续'
  $('cancel').hidden=!clip
  $('cancel').textContent=trial?'结束试音':'放弃草稿'
  $('rec').textContent=trial?'重新试音':clip||saved[row.key]?'重新录制':'开始录音'
  $('testMic').textContent=trial?'退出试音':'麦克风试音'
}
function setListen(blob){
  const audio=$('listen')
  audio.pause()
  if(audio.src.startsWith('blob:')) URL.revokeObjectURL(audio.src)
  audio.removeAttribute('src')
  if(blob)audio.src=URL.createObjectURL(blob)
  audio.load()
  $('play').textContent='试听'
  listenData=null
  plot($('meter'))
}
async function showBlob(blob,seq){
  if(seq!==clipSeq)return
  setListen(blob)
  const buf=await blob.arrayBuffer()
  if(seq!==clipSeq)return
  listenData=Float32Array.from(new Int16Array(buf,44),v=>v/32768)
  if(!active)plot($('meter'),listenData)
}
function pick(l){
  if(!l)return
  const seq=++clipSeq
  row=l
  clip=null
  blocked=trial=false
  const dur=saved[l.key]
  localStorage.lastTrack=l.kind
  $('asr').classList.toggle('active',kind==='asr')
  $('tts').classList.toggle('active',kind==='tts')
  $('tag').textContent=l.style+'　'+String(filtered().indexOf(l)+1).padStart(3,'0')
  $('split').textContent=splits[l.split]
  $('prompt').textContent=l.text
  $('inputState').className='dot'+(dur?' ok':'')
  $('inputState').textContent=dur?'已保存':'准备录音'
  $('elapsed').textContent=timeLabel(dur||0)
  $('level').textContent=''
  $('tip').className=issues[l.key]?'warn':''
  $('tip').textContent=issues[l.key]?.join('，')||(dur?'重录保存后，原录音会自动备份。':'只读上面这句话。')
  $('guide').textContent=l.split==='train'?'开口前和读完后各留一点空白。录音只保存在这台电脑上。':'验证和测试录音建议换个时段再录，不要照搬训练录音。'
  setListen(null)
  if(dur)fetch('/api/clip/'+l.key).then(res=>{if(!res.ok)throw Error('没找到原录音。');return res.blob()}).then(blob=>showBlob(blob,seq)).catch(error)
  queue(true)
  updateControls()
}
function changeTrack(k){
  if(!canLeave())return
  pilotMode(false)
  kind=k
  page=0
  resetFilters()
  pick(filtered().find(r=>!saved[r.key])||filtered()[0])
}
$('jump').onsubmit=e=>{
  e.preventDefault()
  const item=filtered()[Number($('number').value)-1]
  if(!item||!canLeave())return
  pilotMode(false)
  resetFilters()
  $('number').value=''
  $('number').blur()
  pick(item)
}
$('asr').onclick=()=>changeTrack('asr')
$('tts').onclick=()=>changeTrack('tts')
$('batch').onchange=$('filter').onchange=()=>{
  clearTimeout(autoTimer)
  page=0
  const pool=subset()
  if(!clip&&!busy&&!active&&pool.length)pick(pool.find(r=>!saved[r.key])||pool[0])
  else queue()
}
$('next').onclick=()=>{
  if(!canLeave())return
  let r=nextRow()
  if(!r){resetFilters();r=nextRow()}
  if(!r)error(pilot?'六句试录已完成。':'这一类已经全部录完。')
  pick(r||row)
}

// 只保留一条未提交的草稿，提交后清空。试音与指令输入不持久化。
function cacheDraft(blob){
  return new Promise(resolve=>{
    const reader=new FileReader()
    reader.onload=()=>{
      try{localStorage.setItem(draftKey,JSON.stringify({key:row.key,text:row.text,url:reader.result}))}
      catch{error('浏览器草稿空间不足，刷新前请先保存录音。')}
      resolve()
    }
    reader.onerror=resolve
    reader.readAsDataURL(blob)
  })
}
async function review(blob,test=false,restored=false){
  trial=test
  clip=blob
  blocked=true
  if(!trial&&!restored) await cacheDraft(blob)
  await showBlob(blob,++clipSeq)
  $('tip').textContent='正在检查音量…'
  $('inputState').textContent=trial?'试音':restored?'已恢复草稿':'未保存'
  $('elapsed').textContent=timeLabel((blob.size-44)/32000)
  try{
    const stat=await api(test?'check':'check?key='+row.key,blob)
    blocked=!!stat.fail
    $('level').textContent='峰值 '+stat.peak_db+' dBFS'
    $('tip').textContent=stat.fail||stat.notes.join('，')||'音量正常，建议试听。'
    $('tip').className=(stat.fail||stat.notes.length)?'warn':'good'
    if(trial) $('tip').textContent+=' （不保存）'
  }catch(e){$('tip').textContent='质检没完成，请检查服务后刷新草稿。';error(e)}
  updateControls()
}
async function initStudio(data){
  lines=data.lines
  saved=data.saved
  modified=data.modified||{}
  issues=data.issues
  let draft
  try{draft=JSON.parse(localStorage.getItem(draftKey)||'null')}catch{error('上次的草稿无法读取。')}
  const pending=draft && lines.find(l=>l.key===draft.key&&l.text===draft.text)
  kind=pending?.kind||(localStorage.lastTrack==='tts'?'tts':'asr')
  if((location.hash==='#pilot'||localStorage.sixSentences==='1')&&(!pending||pilotRows().includes(pending))){
    kind='tts'
    pilotMode(true)
  }
  resetFilters()
  pick(pending||subset().find(l=>!saved[l.key])||subset()[0])
  if(pending){
    const blob=await (await fetch(draft.url)).blob()
    await review(blob,false,true)
    error('已恢复上一条未保存的录音。')
  }
}
$('cancel').onclick=()=>{if(canLeave())pick(row)}
$('play').onclick=()=>{
  if(active||busy||!$('listen').src)return
  clearTimeout(autoTimer)
  if($('listen').paused)$('listen').play().catch(error)
  else $('listen').pause()
}
$('listen').onplay=()=>$('play').textContent='暂停'
$('listen').onpause=()=>$('play').textContent='试听'
$('listen').ontimeupdate=()=>{
  if(listenData&&!active)plot($('meter'),listenData,false,$('listen').currentTime/$('listen').duration||0)
}
$('save').onclick=async()=>{
  if(!clip||busy||active||blocked||trial)return
  busy=true
  try{
    const old=row
    const stat=await api('clip/'+row.key+(saved[row.key]?'?retake=1':''),clip)
    saved[row.key]=stat.duration
    modified[row.key]=Date.now()
    localStorage.removeItem(draftKey)
    if(stat.notes.length)issues[row.key]=stat.notes
    else delete issues[row.key]
    const next=nextRow()
    pick(next||old)
    if(!next){
      error(pilot?'六句试录已完成，录音已经保存。':filtered().every(r=>saved[r.key])?'这一类录完了。':'当前分组录完了，可选择下一组。')
    }else if(next.style!==old.style||next.split!==old.split){
      error('本组已保存。接下来是'+next.style+'，准备好后按空格。')
    }else if($('continuous').checked){
      $('tip').textContent='即将开始下一句，按 Esc 暂停。'
      autoTimer=setTimeout(()=>{
        if(view==='studio'&&!document.hidden&&!clip&&row===next&&$('continuous').checked)record()
      },1100)
    }else $('tip').textContent='上一条已保存。'
  }catch(e){error(e)}finally{busy=false}
}
$('rec').onclick=()=>record(trial)
$('testMic').onclick=()=>{
  if(trial&&!active){if(canLeave())pick(row)}
  else if(!active||active.test)record(true)
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearTimeout(autoTimer)})
