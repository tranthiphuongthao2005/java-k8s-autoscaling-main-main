import {useEffect,useState} from 'react'
import {ArrowLeft,Upload,ChevronRight,Download,RotateCcw} from 'lucide-react'
import {api,get,num} from './data'
import {policies,profiles,type Policy,type Profile,type exportConfig} from './config'
import './results.css'
import {Recovery,type RecoveryData} from './Recovery'
import {ForecastAccuracy,type Trace} from './ForecastAccuracy'
import {ExportLinks} from './ExportLinks'
import {Comparison,type ComparisonSet,type Measures} from './Comparison'

type Base={policy:Policy;profile:Profile;campaign:string;source:string;group?:string;extended?:boolean}
type Run=Base & {id:string;started:string;status:string;files:string[];plan?:ReturnType<typeof exportConfig>;replaced?:boolean;error?:string}
type Group=Base & {valid:number;passed:number;latency_p95_ms:number;http_error_rate:number;slo_violation_rate:number;pod_minutes:number;estimated_resource_cost:number}
export type ResultGroup=Group & Measures
type Data={history:Run[];groups:ResultGroup[];warnings:number;comparisons?:ComparisonSet[]}
type Detail={record:unknown;result:unknown;logs:{at:string;message:string}[];forecast?:Trace|null;recovery?:RecoveryData|null}
const names:Record<string,string>={benchmark:'Benchmark',single:'Chạy đơn',cli:'CLI',import:'JSON nhập'}
const states:Record<string,string>={passed:'Đạt SLO',slo_failed:'Trượt SLO',cancelled:'Đã dừng',interrupted:'Gián đoạn',missing_data:'Thiếu dữ liệu',infrastructure_error:'Lỗi hạ tầng',running:'Đang chạy',checking:'Kiểm tra',resetting:'Ổn định',activating:'Kích hoạt',collecting:'Thu thập'}
states.recovering='Đo hồi phục'
const files:Record<string,string>={recovery:'Hồi phục JSON',forecast:'Dự báo JSON',results:'Kết quả',run:'Hồ sơ lượt',summary:'k6 JSON',samples:'Mẫu NDJSON',resources:'Tài nguyên CSV',policy:'Chính sách YAML'}
function source(r:Base){
  return (r.extended?'Mở rộng · ':'')+names[r.source]+(r.source==='benchmark'?' · '+r.campaign.slice(0,8):r.source==='cli'?' · '+r.campaign:'')
}
function DetailView({run,close,online}:{run:Run;close:()=>void;online:boolean}){
  const [data,set]=useState<Detail>()
  const [error,fail]=useState('')
  const [confirm,show]=useState(false)
  const [busy,wait]=useState(false)
  useEffect(()=>{get<Detail>('/results/'+encodeURIComponent(run.id)).then(set).catch(()=>fail('Không đọc được hồ sơ lượt.'))},[run.id])
  async function rerun(){
    if(!online||!run.plan||busy)return
    show(false);wait(true);fail('')
    try{
      const reply=await fetch(api+'/tasks/experiment',{method:'POST',headers:{'Content-Type':'application/json','X-Lab-Action':'confirm'},
        body:JSON.stringify(run.plan),signal:AbortSignal.timeout(15000)})
      if(!reply.ok)throw new Error(reply.status===409?'Cụm đang bận.':'Không thể bắt đầu lượt chạy.')
      window.location.hash='experiment'
    }catch(e){fail(e instanceof Error?e.message:'Kiểm tra lại kết nối.')}
    finally{wait(false)}
  }
  return <section className="panel">
    <div className="row between wrap"><button className="btn" onClick={close}><ArrowLeft size={16}/>Quay lại</button>
      {run.plan?<button className="btn primary" disabled={!online||busy} onClick={()=>show(true)}><RotateCcw size={16}/>Chạy lại</button>:<small>Thiếu cấu hình đầy đủ để chạy lại</small>}</div>
    <h2>{policies[run.policy]} · {profiles[run.profile]} · {states[run.status]??run.status}</h2>
    <p>{source(run)} · {run.id}</p>
    {run.error&&<div className="notice">{run.error}</div>}
    {error&&<div role="alert" className="notice">{error}</div>}
    <div className="row wrap">{run.files.map(k=><a className="btn" key={k} href={api+'/results/'+encodeURIComponent(run.id)+'/files/'+k}><Download size={15}/>{files[k]}</a>)}</div>
    {data&&<>
      {data.recovery?<Recovery trace={data.recovery}/>:run.plan?.recoverySeconds?<p>Chưa có số liệu hồi phục cho lượt này.</p>:null}
      {run.policy==='forecast'&&<ForecastAccuracy trace={data.forecast}/>}
      {data.result!=null&&<details open><summary>Số đo và đơn giá</summary><pre>{JSON.stringify(data.result,(k,v)=>k==='plan'?undefined:v,2)}</pre></details>}
      <details><summary>Cấu hình và hồ sơ lượt</summary><pre>{JSON.stringify(data.record??run.plan??'Không có cấu hình trong JSON',null,2)}</pre></details>
      <details><summary>{run.source==='benchmark'?'Nhật ký cả đợt':'Nhật ký lượt'} · {data.logs.length} dòng</summary>
        {data.logs.length?<pre>{data.logs.map(l=>new Date(l.at).toLocaleTimeString('vi-VN')+' '+l.message).join('\n')}</pre>:<p>Không có nhật ký đã lưu cho lượt này.</p>}</details>
    </>}
    {confirm&&run.plan&&<div className="overlay"><div className="panel dialog" role="dialog" aria-modal="true">
      <h2>Chạy lại trên kind-autoscale-demo?</h2><p>{policies[run.policy]} · {profiles[run.profile]} · CPU {run.plan.cpuMillis} ms · {run.plan.scenario.stages.reduce((s,x)=>s+parseInt(x.duration),0)} giây · đỉnh {Math.max(run.plan.scenario.startRate,...run.plan.scenario.stages.map(x=>x.target))} RPS</p>
      {!!run.plan.recoverySeconds&&<p>Quan sát thêm {run.plan.recoverySeconds} giây sau khi dừng tải.</p>}
      <p>Thao tác thay đổi chính sách trên cụm và tạo lượt đơn mới với cấu hình gốc. Kết quả cũ được giữ nguyên.</p>
      <div className="row"><button className="btn" onClick={()=>show(false)}>Hủy</button><button className="btn primary" disabled={busy||!online} onClick={rerun}>Xác nhận chạy</button></div>
    </div></div>}
  </section>
}

export function Results({history,demo,online}:{history:boolean;demo:boolean;online:boolean}){
  const [data,set]=useState<Data>()
  const [error,fail]=useState('')
  const [message,tell]=useState('')
  const [policy,filter]=useState('')
  const [profile,load]=useState('')
  const [origin,choose]=useState('')
  const [scope,setScope]=useState('')
  const [group,inspect]=useState('')
  const [run,open]=useState<Run>()
  const [busy,wait]=useState(false)
  async function refresh(){
    try{set(await get<Data>('/results'))}catch{fail('Không đọc được dữ liệu. Hãy kiểm tra API và làm mới.')}
  }
  useEffect(()=>{if(!demo)void refresh()},[demo])
  async function upload(file:File){
    if(demo||busy)return
    wait(true);fail('');tell('')
    try{
      if(file.size>1048576)throw new Error('JSON vượt quá 1 MiB.')
      const reply=await fetch(api+'/results/import',{method:'POST',headers:{'Content-Type':'application/json','X-Lab-Action':'confirm'},body:file,signal:AbortSignal.timeout(15000)})
      const body=await reply.json()
      if(!reply.ok)throw new Error(body.detail||'Không nhập được JSON.')
      filter('');load('');choose('');setScope('');inspect('');tell('Đã nhập lượt '+body.id)
      await refresh()
    }catch(e){fail(e instanceof Error?e.message:'Không nhập được JSON.')}
    finally{wait(false)}
  }
  if(demo)return <div className="notice">Kết quả và lịch sử chỉ khả dụng trong chế độ dữ liệu thật.</div>
  if(run)return <div className="reports"><DetailView run={run} close={()=>open(undefined)} online={online}/></div>
  const match=(r:Base)=>(!policy||policy===r.policy)&&(!profile||profile===r.profile)&&(!origin||origin===r.source)
    &&(!scope||Boolean(r.extended)===(scope==='extended'))
  const groups=data?.groups.filter(match)??[]
  const runs=data?.history.filter(r=>match(r)&&(!group||group===r.group))??[]
  const showRuns=history||!!group
  return <div className="reports">
    <section className="panel">
      <div className="row between wrap">
        <h2>{group?'Các lượt trong nhóm '+group:history?'Lịch sử thực nghiệm':'Trung vị theo cấu hình'}</h2>
        {group?<button className="btn" onClick={()=>inspect('')}><ArrowLeft size={15}/>Về bảng trung vị</button>:
        <label className="btn"><Upload size={16}/>{busy?'Đang nhập…':'Nhập JSON'}<input type="file" accept=".json" className="sr-only" disabled={busy} onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(file)void upload(file)}}/></label>}
      </div>
      {!group&&<div className="row wrap">
        <select className="btn" aria-label="Chính sách" value={policy} onChange={e=>filter(e.target.value)}><option value="">Tất cả chính sách</option>{Object.entries(policies).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select>
        <select className="btn" aria-label="Mẫu tải" value={profile} onChange={e=>load(e.target.value)}><option value="">Tất cả mẫu tải</option>{Object.entries(profiles).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select>
        <select className="btn" aria-label="Phạm vi" value={scope} onChange={e=>setScope(e.target.value)}>
          <option value="">Tất cả phạm vi</option><option value="standard">Không gồm mở rộng</option><option value="extended">Chỉ mở rộng</option>
        </select>
        <select className="btn" aria-label="Nguồn" value={origin} onChange={e=>choose(e.target.value)}><option value="">Tất cả nguồn</option>{Object.entries(names).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select>
      </div>}
      {!showRuns&&!!data?.groups.length&&<ExportLinks scope="all"/>}
      {error&&<div className="notice" role="alert">{error}</div>}
      {message&&<p role="status">{message}</p>}
      {!!data?.warnings&&<div className="notice">{data.warnings} hồ sơ thiếu hoặc sai dữ liệu đã bị loại khỏi thống kê.</div>}
      {!data?!error&&<p>Đang đọc dữ liệu…</p>:!(showRuns?runs:groups).length?<p>Chưa có {showRuns?'lượt':'nhóm hợp lệ'} phù hợp. Bạn có thể nhập một file *-results.json.</p>:
      <div className="table-box">{showRuns?<table><thead><tr><th>Thời điểm chạy / nhập</th><th>Chính sách</th><th>Mẫu tải</th><th>Nguồn</th><th>Trạng thái</th><th>Hồ sơ</th></tr></thead>
        <tbody>{runs.map(r=><tr key={r.id}><td>{new Date(r.started).toLocaleString('vi-VN')}</td><td>{policies[r.policy]}</td><td>{profiles[r.profile]}</td><td>{source(r)}</td>
          <td>{r.replaced?'Đã thay thế':states[r.status]??r.status}{!r.group&&!r.replaced&&' · ngoài thống kê'}</td>
          <td><button className="row" onClick={()=>open(r)}>{r.id.slice(0,8)}<ChevronRight size={15}/></button></td></tr>)}</tbody></table>:
        <table><thead><tr><th>Chính sách / Mẫu tải</th><th>Nguồn</th><th>Đạt / Hợp lệ</th><th>Lỗi HTTP</th><th>P95 (ms)</th><th>Vi phạm</th><th>Pod-phút</th><th>USD</th></tr></thead>
        <tbody>{groups.map(g=><tr key={g.group}>
          <td><button className="row" onClick={()=>inspect(g.group!)}>{policies[g.policy]} · {profiles[g.profile]}<ChevronRight size={15}/></button><small>{g.group}</small></td>
          <td>{source(g)}</td><td><b className={g.passed===g.valid?'ok':'miss'}>{g.passed} / {g.valid}</b></td>
          <td>{num(g.http_error_rate*100,2)}%</td><td>{num(g.latency_p95_ms,2)}</td><td>{num(g.slo_violation_rate*100,2)}%</td><td>{num(g.pod_minutes,3)}</td><td>{num(g.estimated_resource_cost,6)}</td></tr>)}</tbody></table>}</div>}
      <p>{showRuns?'Chọn mã lượt để xem cấu hình, nhật ký và dữ liệu gốc.':'Chọn chính sách trong bảng để xem các lượt. Trung vị gồm cả lượt trượt SLO. Cột Đạt đếm lượt đạt đồng thời P95, lỗi HTTP và tỷ lệ vi phạm.'}</p>
    </section>
    {!showRuns&&data?.comparisons?.length&&groups.length>0?<Comparison sets={data.comparisons} groups={data.groups} visible={groups} source={source} inspect={id=>{filter('');inspect(id)}}/>:null}
  </div>
}
