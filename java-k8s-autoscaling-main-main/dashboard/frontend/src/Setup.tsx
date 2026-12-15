import {useEffect,useState} from 'react'
import {Play} from 'lucide-react'
import {Boxes} from 'lucide-react'
import {RunPanel,useTrial} from './RunPanel'
import {Area,AreaChart,CartesianGrid,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts'
import {Cpu,AudioLines,BrainCircuit,Check,ArrowRight,RotateCcw,Download,Plus,Trash2,SlidersHorizontal,Save,TriangleAlert} from 'lucide-react'
import {defaults,exportConfig,limits,policies,preview,profiles,restore,validate,workload,
  type Policy,type Draft,type Rule} from './config'
import type {Cluster} from './data'
import './setup.css'

const methods=[
  ['cpu',Cpu,'Theo mức sử dụng CPU'],
  ['requests',AudioLines,'Theo lưu lượng mỗi Pod'],
  ['forecast',BrainCircuit,'Theo xu hướng tải dự báo'],
  ['fixed',Boxes,'Mốc so sánh · 1–5 Pod cố định']
] as const
const shapes=[
  ['burst','Tăng đột biến','0,22 15,22 19,5 41,5 45,22 60,22'],
  ['periodic','Theo chu kỳ','0,22 6,22 15,5 24,22 33,5 42,22 51,5 60,22'],
  ['ramp','Tăng dần','0,22 10,22 37,5 48,5 60,22'],
  ['stress','Mở rộng · tối đa 20 RPS','0,22 12,22 24,14 36,4 48,4 60,22'],
  ['custom','Tùy chỉnh','0,22 12,12 25,16 42,5 60,18']
] as const

type FormProps={draft:Draft;change:(d:Draft)=>void;errors:Record<string,string>}
type FieldProps={label:string;unit:string;value:number|undefined;rule:Rule;error?:string;set:(n:number)=>void}
function Field({label,unit,value,rule,error,set}:FieldProps){
  return <label className="config-field">{label}
    <span><input type="number" required value={Number.isFinite(value)?value:''} min={rule[0]} max={rule[1]}
      step={rule[2]} aria-label={label} aria-invalid={!!error} onChange={e=>set(e.target.valueAsNumber)}/><small>{unit}</small></span>
    {error&&<small role="alert">{error}</small>}
  </label>
}

function Policies({draft:d,change,errors,cluster}:FormProps & {cluster:Cluster}){
  const name=d.policy, settings=d.settings[name]
  function field(key:keyof typeof settings,label:string,unit:string,rule:Rule){
    return <Field key={key} label={label} unit={unit} value={settings[key]} error={errors[name+'.'+key]} rule={rule}
      set={n=>change({...d,settings:{...d.settings,[name]:{...settings,[key]:n}}})}/>
  }
  const valid=!Object.keys(errors).some(k=>k.startsWith(name+'.'))
  return <>
    <div className="method-list">
      {methods.map(([id,Icon,subtitle])=>{
        const status=cluster.policies?.[id]?.status
        const active=status==='active'||status==='ready'
        return <button key={id} disabled={!valid&&id!==name} aria-pressed={name===id} className="panel choice"
          onClick={()=>change({...d,policy:id})}>
          <span className="row"><span className="icon"><Icon size={20}/></span>
            {active&&<span className="badge good"><i/>Đang chạy</span>}<span className="radio ml-auto">{name===id&&<Check size={13}/>}</span>
          </span>
          <b>{policies[id]}</b><span className="note">{subtitle}</span>
        </button>
      })}
    </div>
    <div className="config-layout">
      <section className="panel">
        <h2>Thông số {policies[name]}</h2>
        <div className="config-fields">
          {name==='fixed'?<Field label="Số Pod cố định" unit="Pod" value={settings.min} rule={limits.fixed} error={errors['fixed.min']}
            set={n=>change({...d,settings:{...d.settings,fixed:{min:n,max:n}}})}/>:<>
          {field('min','Số Pod tối thiểu','Pod',limits.pods)}
          {field('max','Số Pod tối đa','Pod',limits.pods)}
          {name==='cpu'?field('target','Ngưỡng CPU','%',limits.cpu):field('target','Lưu lượng mục tiêu','RPS/Pod',limits.rps)}
          {name==='forecast'?field('horizon','Dự báo trước','giây',limits.horizon):field('up','Ổn định khi tăng Pod','giây',limits.window)}
          {field('down','Ổn định khi giảm Pod','giây',limits.window)}
          {name==='forecast'&&field('samples','Lịch sử dự báo','mẫu',limits.samples)}
          </>}
        </div>
      </section>
      <section className="panel config-summary">
        <h2>Cách điều chỉnh Pod</h2>
        {name==='fixed'?<p>Tắt HPA và Forecast trong lượt thử, chờ đủ Pod Ready rồi tạo tải. Sau lượt thử, khôi phục số Pod và chính sách ban đầu.</p>:<>
        <p>{name==='cpu'?'HPA so sánh CPU trung bình với mức yêu cầu 200m của mỗi Pod.':
          name==='requests'?'HPA lấy tổng RPS từ Prometheus Adapter rồi chia cho lưu lượng mục tiêu mỗi Pod.':
          'Bộ dự báo dùng hồi quy tuyến tính trên các mẫu cách nhau 10 giây. Tăng Pod ngay khi tải dự báo yêu cầu.'}</p>
        {valid&&<>
          <div><span>Phạm vi</span><b>{settings.min} – {settings.max} Pod</b></div>
          <div><span>{name==='cpu'?'CPU mục tiêu':'Mục tiêu mỗi Pod'}</span><b>{name==='cpu'?settings.target!*2+'m':settings.target+' RPS'}</b></div>
          {name==='forecast'&&<div><span>Khoảng lịch sử</span><b>{(settings.samples!-1)*10} giây</b></div>}
          <div><span>Ổn định khi giảm</span><b>{settings.down} giây</b></div>
        </>}
        </>}
      </section>
    </div>
  </>
}

function Experiment({draft:d,change,errors}:FormProps){
  const name=d.profile
  const load=name==='custom'?d.custom:d.load[name]
  const stages=d.custom.stages
  function setLoad(key:string,n:number){
    if(name==='custom')change({...d,custom:{...d.custom,base:n}})
    else change({...d,load:{...d.load,[name]:{...d.load[name],[key]:n}}})
  }
  function setStages(next:typeof stages){change({...d,custom:{...d.custom,stages:next}})}
  function field(key:'cpuMillis'|'latencyMs'|'errorPct'|'violationPct',label:string,unit:string,rule:Rule){
    return <Field label={label} value={d[key]} unit={unit} rule={rule} error={errors[key]} set={n=>change({...d,[key]:n})}/>
  }
  const valid=!Object.keys(errors).some(k=>k.startsWith(name+'.')||(name==='custom'&&/^(seconds|target|stages)/.test(k)))
  const graph=valid?preview(d):null
  const rate=name==='stress'?limits.stressRate:limits.base
  return <>
    <div className="profile-list">
      {shapes.map(([id,text,line])=><button className="panel choice" key={id} disabled={!valid&&id!==name} aria-pressed={name===id} onClick={()=>change({...d,profile:id})}>
        <span className="row between"><svg viewBox="0 0 60 28" width="64" height="30" aria-hidden="true"><polyline points={line} stroke="currentColor" strokeWidth="2.4" strokeLinejoin="round" fill="none"/></svg><span className="radio">{id===name&&<Check size={13}/>}</span></span>
        <b>{profiles[id]}</b><span className="note">{text}</span></button>)}
    </div>
    <div className="config-layout experiment">
      <section className="panel">
        <div className="row between wrap"><h2>Thiết lập tải</h2><a href="#policies" className="edit-link row"><SlidersHorizontal size={14}/>Chỉnh chính sách</a></div>
        <div className="config-fields">
          <label className="config-field">Chính sách
            <select value={d.policy} onChange={e=>change({...d,policy:e.target.value as Policy})}>
              {methods.map(([id])=><option key={id} value={id}>{policies[id]}</option>)}
            </select>
          </label>
          {field('cpuMillis','CPU mỗi request','ms',name==='stress'?limits.stressCpu:limits.cpuMillis)}
          <Field label="Tải ban đầu" unit="RPS" rule={rate} error={errors[name+'.base']} value={load.base} set={v=>setLoad('base',v)}/>
          {name!=='custom'&&<>
            <Field label="Đỉnh tải" unit="RPS" rule={rate} error={errors[name+'.peak']} value={d.load[name].peak} set={v=>setLoad('peak',v)}/>
            <Field label="Tổng thời gian" unit="giây" rule={name==='stress'?limits.stressDuration:limits.duration} error={errors[name+'.duration']} value={d.load[name].duration} set={v=>setLoad('duration',v)}/>
          </>}
        </div>
        {name==='stress'&&<p className="note mt-4">Thử nghiệm mở rộng · tăng tải qua 5 giai đoạn, tối đa 20 RPS, 120 giây và 200 ms CPU mỗi yêu cầu.</p>}
        {name==='custom'&&<div className="custom-stages">
          {stages.map((s,i)=><div key={i} className="stage">
            <b>{i+1}</b>
            <Field label="Thời gian" unit="giây" rule={limits.seconds} error={errors['seconds'+i]} value={s.seconds}
              set={n=>setStages(stages.map((item,j)=>i===j?{...s,seconds:n}:item))}/>
            <Field label="Tải cuối" unit="RPS" rule={limits.target} error={errors['target'+i]} value={s.target}
              set={n=>setStages(stages.map((item,j)=>i===j?{...s,target:n}:item))}/>
            <button aria-label={'Xóa giai đoạn '+(i+1)} disabled={stages.length===1} onClick={()=>setStages(stages.filter((_,j)=>i!==j))}><Trash2 size={16}/></button>
          </div>)}
          {errors.stages&&<small role="alert">{errors.stages}</small>}
          <button className="btn" disabled={stages.length>=12} onClick={()=>setStages([...stages,{seconds:10,target:d.custom.base}])}><Plus size={16}/>Thêm giai đoạn</button>
        </div>}
      </section>
      <section className="panel preview">
        <div className="row between wrap"><h2>Xem trước tải</h2><span className="badge good">{profiles[name]}</span></div>
        {graph?<><div className="preview-plot">
          <ResponsiveContainer width="100%" height="100%"><AreaChart data={graph.points} margin={{left:-29,right:12,top:10,bottom:0}}>
            <defs><linearGradient id="workload" x1="0" y1="0" x2="0" y2="1"><stop stopColor="var(--green)" stopOpacity=".27"/><stop offset="1" stopColor="var(--green)" stopOpacity=".02"/></linearGradient></defs>
            <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="4 4"/>
            <XAxis type="number" domain={[0,graph.duration]} dataKey="time" tickFormatter={t=>t+'s'} axisLine={false} tickLine={false}/>
            <YAxis allowDecimals={false} axisLine={false} tickLine={false}/>
            <Tooltip labelFormatter={v=>v+' giây'} contentStyle={{background:'var(--panel)',border:'1px solid var(--border)',borderRadius:10}}/>
            <Area type="linear" name="RPS" dataKey="rate" dot={{r:3,fill:'var(--panel)'}} strokeWidth={2.5} stroke="var(--green)" fill="url(#workload)" isAnimationActive={false}/>
          </AreaChart></ResponsiveContainer>
        </div>
        <div className="estimates">
          <div>Thời lượng<b>{graph.duration} s</b></div>
          <div>Đỉnh tải<b>{graph.peak} RPS</b></div>
          <div>Yêu cầu dự kiến<b>≈ {graph.requests.toLocaleString('vi-VN')}</b></div>
        </div>
        <div className="note">{workload(d).stages.length} giai đoạn · {policies[d.policy]} · {d.settings[d.policy].min}–{d.settings[d.policy].max} Pod</div></>:<div className="empty">Kiểm tra các thông số tải để xem biểu đồ.</div>}
      </section>
    </div>
    <section className="panel"><h2>Đo hồi phục sau tải</h2>
      <div className="config-fields">
        <label className="config-field">Thời gian quan sát
          <select value={d.recoverySeconds??0} onChange={e=>change({...d,recoverySeconds:Number(e.target.value)})}>
            <option value={0}>Tắt</option>
            {[60,120,180].map(n=><option key={n} value={n}>{n} giây</option>)}
          </select>
        </label>
      </div>
      <p className="note mt-4">Tiếp tục theo dõi Pod sau khi k6 kết thúc. Chi phí sau tải được báo cáo riêng trong Lịch sử. Với Fixed Replicas, giữ nguyên số Pod đến hết thời gian quan sát.</p>
    </section>
    <section className="panel"><h2>Mục tiêu dịch vụ (SLO)</h2>
      <div className="config-fields slo-fields">
        {field('latencyMs','P95 dưới','ms',limits.latencyMs)}
        {field('errorPct','Tỷ lệ lỗi HTTP dưới','%',limits.percent)}
        {field('violationPct','Tỷ lệ vi phạm dưới','%',limits.percent)}
      </div>
      <div className="note mt-4">Một request vi phạm khi mã HTTP khác 200 hoặc thời gian phản hồi vượt ngưỡng độ trễ đã chọn.</div>
    </section>
  </>
}

export function Setup({experiment,demo,cluster}:{experiment:boolean;demo:boolean;cluster:Cluster}){
  const key='scalelab.draft.v1.'+(demo?'sample':'local')
  const [draft,edit]=useState(()=>{
    try{return restore(localStorage.getItem(key))}catch{return defaults}
  })
  const [message,notify]=useState('')
  const trial=useTrial(demo)
  const [confirm,ask]=useState(false)
  const [selected,select]=useState('')
  const active=trial.job?.status==='running'
  useEffect(()=>{
    if(active&&trial.job){select(trial.job.id);ask(false)}
  },[active,trial.job?.id])
  const errors=validate(draft)
  const invalid=Object.keys(errors).length>0
  function change(next:Draft){
    edit(next)
    if(Object.keys(validate(next)).length){notify('');return}
    try{
      localStorage.setItem(key,JSON.stringify(next))
      notify('Đã lưu bản nháp trên trình duyệt')
    }catch{notify('Không lưu được trên trình duyệt. Hãy tải cấu hình JSON.')}
  }
  function reset(){
    if(!experiment){
      const k=draft.policy
      change({...draft,settings:{...draft.settings,[k]:defaults.settings[k]}})
    }else{
      const k=draft.profile
      const clean={...draft,recoverySeconds:0,cpuMillis:defaults.cpuMillis,latencyMs:defaults.latencyMs,
        errorPct:defaults.errorPct,violationPct:defaults.violationPct}
      change(k==='custom'?{...clean,custom:defaults.custom}:{...clean,load:{...clean.load,[k]:defaults.load[k]}})
    }
  }
  function download(){
    const file=new Blob([JSON.stringify(exportConfig(draft),null,2)+'\n'],{type:'application/json'})
    const a=document.createElement('a')
    a.href=URL.createObjectURL(file)
    a.download='scalelab-'+draft.policy+'-'+draft.profile+'.json'
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  const props={draft,change,errors}
  const canStart=!demo&&!invalid&&!active&&!trial.busy&&trial.status==='ready'&&cluster.status==='connected'
  if(trial.job&&(active||(experiment&&selected===trial.job.id)))return <div className="setup">
    {trial.error&&<div className="notice" role="alert">{trial.error}</div>}
    {experiment?<RunPanel job={trial.job} stop={()=>trial.send()} busy={trial.busy}
      offline={trial.status==='offline'} dismiss={()=>select('')}/>:
      <div className="notice row wrap">Chính sách đang khóa trong lúc chạy thực nghiệm.
        <a href="#experiment" className="ml-auto underline">Theo dõi lượt chạy</a></div>}
  </div>
  return <div className="setup">
    {!demo&&trial.status==='occupied'&&<div className="notice">Cụm đang thực hiện tác vụ quản lý.</div>}
    {trial.error&&<div className="notice" role="alert">{trial.error}</div>}
    {experiment&&trial.job&&<div className="row between wrap note">
      <span>Lượt gần nhất · {policies[trial.job.plan.policy]} · {profiles[trial.job.plan.profile]}</span>
      <button className="edit-link" onClick={()=>select(trial.job!.id)}>Xem lượt gần nhất</button></div>}
    <div className="row between wrap draft-note">
      <span>{demo?'Bản nháp mẫu':'Bản nháp cho lượt tiếp theo'} · Chưa áp dụng lên cluster</span>
      <button className="row" onClick={reset}><RotateCcw size={14}/>{experiment?'Đặt lại tải và SLO':'Đặt lại chính sách'}</button>
    </div>
    {experiment?<Experiment {...props}/>:<Policies {...props} cluster={cluster}/>}
    <div className="row between wrap panel draft-footer">
      {invalid?<div className="row" role="alert"><TriangleAlert size={16}/>Kiểm tra các ô báo lỗi trước khi lưu.</div>:
        <div className="row note" role="status"><Save size={16}/>{message||'Tự lưu khi thông số hợp lệ'}</div>}
      <div className="row wrap">
        <button disabled={invalid} className="btn" onClick={download}><Download size={16}/>Tải cấu hình JSON</button>
        {experiment&&<button className="btn primary" disabled={!canStart} onClick={()=>ask(true)}><Play size={16}/>Bắt đầu thực nghiệm</button>}
        {!experiment&&<button disabled={invalid} className="btn primary" onClick={()=>{location.hash='experiment'}}>Thiết kế tải <ArrowRight size={16}/></button>}
      </div>
    </div>
    {experiment&&demo&&<span className="note">Chuyển sang dữ liệu thật để chạy k6.</span>}
    {trial.status==='offline'&&<div className="notice">Chưa kết nối được dịch vụ thực nghiệm.</div>}
    {confirm&&canStart&&<div className="overlay"><section className="panel dialog" role="dialog" aria-modal="true">
      <h2>Chạy {profiles[draft.profile]} với {policies[draft.policy]}?</h2>
      {!!draft.recoverySeconds&&<p>Giữ khóa cụm để đo thêm {draft.recoverySeconds} giây sau tải.</p>}
      <p>Cụm kind-autoscale-demo sẽ về 1 Pod, chuyển chính sách và tạo tải trong {preview(draft).duration} giây, tối đa {preview(draft).peak} RPS. {draft.policy==='fixed'? `Giữ ${draft.settings.fixed.min} Pod rồi khôi phục chính sách trước đó.`:'Chính sách mới vẫn hoạt động khi lượt chạy hoàn tất.'}</p>
      <div className="row justify-end">
        <button className="btn" onClick={()=>ask(false)}>Quay lại</button>
        <button className="btn primary" onClick={()=>{ask(false);trial.send(draft)}}>Xác nhận chạy</button>
      </div>
    </section></div>}
  </div>
}
