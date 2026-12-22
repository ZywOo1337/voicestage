// 每句的顺序只抽取一次，揭晓后保持顺序。评分不传出当前页面。
const originalLabels=labels.map(v=>[...v])
const cases=Object.values(D).flat()
let revealed=false
function shuffle(){
  for(const entry of cases){
    entry.original ??= [...entry.tracks]
    entry.order=Math.random()<.5?[0,1,2]:[0,2,1]
    entry.tracks=entry.order.map(i=>entry.original[i])
    entry.answers={}
  }
}
function scores(){
  const keys=['tone','flow']
  const results=keys.map(k=>{
    const count=[0,0,0]
    for(const entry of cases){
      const n=entry.answers[k]
      if(n!==undefined)count[entry.order[n]]++
    }
    return count
  })
  for(const btn of document.querySelectorAll('.vote button')){
    const key=btn.parentElement.dataset.key
    btn.setAttribute('aria-pressed',item().answers[key]===Number(btn.value))
    btn.disabled=revealed
  }
  const done=cases.filter(e=>keys.every(k=>e.answers[k]!==undefined)).length
  $('score').textContent=revealed?
    results.map(([tie,small,large],i)=>(i?'更自然':'更像本人')+'　0.6B '+small+' 票　1.7B '+large+' 票　相近 '+tie+' 票').join('\n'):
    '已评完 '+done+' / '+cases.length+' 句。选择仅保留在本页，刷新会清空。'
}
prepareItem=()=>{
  for(const n of [1,2]){
    const letter=n===1?'A':'B'
    const [model,desc]=originalLabels[item().order[n]]
    labels[n][0]=revealed?letter+' · '+model:'版本 '+letter
    labels[n][1]=revealed?desc:'随机顺序'
  }
  scores()
}
for(const btn of document.querySelectorAll('.vote button')){
  btn.onclick=()=>{
    if(revealed)return
    const key=btn.parentElement.dataset.key, n=Number(btn.value)
    if(item().answers[key]===n)delete item().answers[key]
    else item().answers[key]=n
    scores()
  }
}
$('reveal').onclick=()=>{
  if(revealed)shuffle()
  revealed=!revealed
  $('reveal').textContent=revealed?'重新盲听':'揭晓结果'
  $('metrics').hidden=!revealed
  $('metrics').open=false
  show()
}
shuffle()
