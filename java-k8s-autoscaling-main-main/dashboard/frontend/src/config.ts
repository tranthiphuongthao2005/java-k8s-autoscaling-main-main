export const policies = {cpu:'HPA CPU', requests:'HPA RPS', forecast:'Forecast'}
export const profiles = {burst:'Burst', periodic:'Periodic', ramp:'Ramp', custom:'Custom'}
export type Policy = keyof typeof policies
export type Profile = keyof typeof profiles
export type Stage = {seconds:number; target:number}
export type Settings = {min:number; max:number; target:number; up?:number; down:number; samples?:number; horizon?:number}
export type Draft = {
  policy: Policy
  settings: Record<Policy,Settings>
  profile: Profile
  load: Record<Exclude<Profile,'custom'>,{base:number;peak:number;duration:number}>
  custom: {base:number; stages:Stage[]}
  cpuMillis:number
  latencyMs:number
  errorPct:number
  violationPct:number
}
export const defaults:Draft = {
  policy:'cpu',
  settings:{
    cpu:{min:1,max:5,target:70,up:30,down:60},
    requests:{min:1,max:5,target:2,up:0,down:60},
    forecast:{min:1,max:5,target:2,down:60,samples:6,horizon:30}
  },
  profile:'burst',
  load:{
    burst:{base:2,peak:6,duration:140},
    periodic:{base:2,peak:4,duration:140},
    ramp:{base:2,peak:6,duration:140}
  },
  custom:{base:2,stages:[{seconds:30,target:2},{seconds:40,target:5},{seconds:40,target:5},{seconds:30,target:2}]},
  cpuMillis:100, latencyMs:500, errorPct:1, violationPct:5
}

export function workload(d:Draft){
  const profile=d.profile
  if(profile==='custom')return d.custom
  const {base,peak,duration}=d.load[profile]
  // Scale cumulative boundaries to whole seconds without changing total duration.
  const [boundaries,targets]={
    burst:[[30,40,100,110,140],[base,peak,peak,base,base]],
    periodic:[[20,40,60,80,100,120,140],[base,peak,base,peak,base,peak,base]],
    ramp:[[20,80,110,140],[base,peak,peak,base]]
  }[profile]
  const ends=boundaries.map(t=>Math.round(t*duration/140))
  return {base, stages:ends.map((end,i)=>({seconds:end-(ends[i-1]??0),target:targets[i]}))}
}

export function preview(d:Draft){
  const {base,stages}=workload(d)
  const points=[{time:0,rate:base}]
  let requests=0
  for(const {seconds,target} of stages){
    const last=points[points.length-1]
    requests+=(last.rate+target)*seconds/2
    points.push({time:last.time+seconds,rate:target})
  }
  return {points,requests:Math.round(requests),duration:points[points.length-1].time,
          peak:Math.max(...points.map(p=>p.rate))}
}

export type Rule = readonly [number,number,number]
export const limits = {
  pods:[1,10,1],cpu:[1,100,1],rps:[0.1,100,0.1],window:[0,3600,1],
  samples:[2,13,1],horizon:[1,120,1],base:[1,100,1],target:[0,100,1],
  duration:[20,180,1],seconds:[1,180,1],cpuMillis:[1,2000,1],
  latencyMs:[1,60000,1],percent:[0.01,100,0.01]
} as const
export function inRange(value:number|undefined,[min,max,step]:Rule){
  return typeof value==='number' && value>=min && value<=max &&
    Math.abs(value/step-Math.round(value/step))<1e-7
}

export function validate(d:Draft){
  const errors:Record<string,string>={}
  function check(key:string,value:number|undefined,rule:Rule){
    if(!inRange(value,rule))errors[key]='Nhập từ '+rule[0]+' đến '+rule[1]+(rule[2]===1?' (số nguyên)':' · bước '+rule[2])
  }
  for(const name of Object.keys(policies) as Policy[]){
    const p=d.settings[name]
    const prefix=name+'.'
    check(prefix+'min',p.min,limits.pods)
    check(prefix+'max',p.max,limits.pods)
    if(p.min>p.max)errors[prefix+'max']='Tối đa phải ≥ tối thiểu'
    check(prefix+'target',p.target,name==='cpu'?limits.cpu:limits.rps)
    check(prefix+'down',p.down,limits.window)
    if(name==='forecast'){
      check(prefix+'samples',p.samples,limits.samples)
      check(prefix+'horizon',p.horizon,limits.horizon)
    } else check(prefix+'up',p.up,limits.window)
  }
  for(const name of ['burst','periodic','ramp'] as const){
    const load=d.load[name]
    check(name+'.base',load.base,limits.base)
    check(name+'.peak',load.peak,limits.base)
    if(load.peak<=load.base)errors[name+'.peak']='Đỉnh tải phải cao hơn tải nền'
    check(name+'.duration',load.duration,limits.duration)
  }
  check('custom.base',d.custom.base,limits.base)
  const stages=d.custom.stages
  if(!Array.isArray(stages)||stages.length<1||stages.length>12)errors.stages='Cần 1–12 giai đoạn'
  else {
    stages.forEach((s,i)=>{
      check('seconds'+i,s.seconds,limits.seconds)
      check('target'+i,s.target,limits.target)
    })
    if(!inRange(stages.reduce((n,s)=>n+s.seconds,0),limits.duration))
      errors.stages='Tổng thời lượng phải từ 20 đến 180 giây'
  }
  check('cpuMillis',d.cpuMillis,limits.cpuMillis)
  check('latencyMs',d.latencyMs,limits.latencyMs)
  check('errorPct',d.errorPct,limits.percent)
  check('violationPct',d.violationPct,limits.percent)
  return errors
}

export function restore(raw:string|null):Draft{
  try{
    const d=JSON.parse(raw??'null')
    if(Object.hasOwn(policies,d.policy)&&Object.hasOwn(profiles,d.profile)&&!Object.keys(validate(d)).length)return d
  }catch{ /* A partial or older browser draft cannot be used. */ }
  return defaults
}

export function exportConfig(d:Draft){
  if(Object.keys(validate(d)).length)throw new Error('Cấu hình chưa hợp lệ')
  const {base,stages}=workload(d)
  return {
    version:1,policy:d.policy,settings:d.settings[d.policy],profile:d.profile,cpuMillis:d.cpuMillis,
    scenario:{executor:'ramping-arrival-rate',startRate:base,timeUnit:'1s',
      stages:stages.map(s=>({duration:s.seconds+'s',target:s.target})),preAllocatedVUs:100,maxVUs:300},
    slo:{latencyMs:d.latencyMs,errorRate:d.errorPct/100,violationRate:d.violationPct/100}
  }
}
