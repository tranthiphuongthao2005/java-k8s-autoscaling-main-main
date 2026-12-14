export type Point = {time:number; cpu:number|null; ram:number|null; rps:number|null; pods:number|null}
export type Metric = Exclude<keyof Point,'time'>
export type Pod = {name:string; phase:string; ready:boolean; restarts:number}
export type Cluster = {
  status:string; reason?:string; context:string; namespace:string
  application?: {desired?:number; current?:number; ready?:number; status:string}
  policies?: Record<string,{status:string}>; pods?:Pod[]; metrics_server?:string; adapter?:string
}
export type Environment = {tools:Record<string,string>; services:Record<string,{port:number;status:string}>; docker_engine:string;cluster:Cluster}
export type Job = {id:string;action:string;status:string;step:string;error:string|null;started_at:string;logs?:{id:number;message:string}[]}
export const api='http://127.0.0.1:8000/api'
export async function get<T>(path:string,post=false):Promise<T>{
  const response=await fetch(api+path,{signal:AbortSignal.timeout(35000),...(post?{method:'POST',headers:{'X-Lab-Action':'confirm'}}:{})})
  if(!response.ok) throw new Error((await response.json()).detail || response.statusText)
  return response.json()
}
export const unavailable:Cluster={status:'unavailable',reason:'backend',context:'kind-autoscale-demo',namespace:'default'}
export const demoEnv:Environment={
  tools:{docker:'installed',kind:'installed',kubectl:'installed',helm:'installed',k6:'installed',python:'installed',node:'installed',bash:'installed'},
  docker_engine:'ready',services:{spring_boot:{port:8080,status:'ready'},prometheus:{port:9090,status:'ready'},grafana:{port:3000,status:'ready'}},
  cluster:{...unavailable,status:'connected',reason:undefined,application:{desired:4,current:4,ready:4,status:'ready'},
    metrics_server:'ready',adapter:'ready',policies:{cpu:{status:'absent'},requests:{status:'active'},forecast:{status:'absent'}},
    pods:['6mqrw','bpz4k','k8f5n','xw7hs'].map(id=>({name:'autoscale-demo-7c8f6d59b9-'+id,phase:'Running',ready:true,restarts:0}))}
}
export function sample(minutes:number):Point[]{
  const end=Math.floor(Date.now()/60000)*60
  const curve=[1.2,1.8,1.4,2.6,2.1,3.8,4.4,3.8,4.5,3.1,2.4,2.9,2.5,4.2,5.6,5.1,6.6,7.8,7.2,8.3,6.2,5.7,4.6,5.4,4.8,5.4,6.8,6.1,7.2,6.5,7.4]
  return Array.from({length:61},(_,i)=>{
    const j=Math.floor(i/2)
    const rps=i%2?(curve[j]+curve[j+1])/2+Math.sin(i*12)*.23:curve[j]
    return {time:end-(60-i)*minutes,rps,pods:i<10?1:i<17?2:i<31?3:i<37?4:i<45?5:i<49?4:i<55?3:4,
      cpu:.12*rps+.11+.07*Math.sin(i*.87),ram:.23+.12*rps+.09*Math.cos(i*.46)}
  })
}
export const clock=(ms:number)=>new Date(ms).toLocaleTimeString('vi-VN',{hour:'2-digit',minute:'2-digit',hour12:false})
export function num(v:number|null|undefined,d=0){return v==null?'—':v.toLocaleString('vi-VN',{maximumFractionDigits:d,minimumFractionDigits:d})}
