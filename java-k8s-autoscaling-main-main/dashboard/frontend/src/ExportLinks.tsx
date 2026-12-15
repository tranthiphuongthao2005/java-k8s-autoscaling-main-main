import {Download} from 'lucide-react'
import {api} from './data'

export function ExportLinks({scope}:{scope:string}){
  const label=scope==='all'?'Xuất tất cả nhóm, kể cả ngoài bộ lọc':'Xuất bộ so sánh đang chọn'
  return <div role="group" aria-label={label} className="row wrap">
    <small>{label}</small>
    {['csv','json','pdf'].map(kind=><a key={kind} className="btn" href={api+'/results/export/'+scope+'/'+kind}
      download={'scalelab-'+scope+'.'+kind}><Download size={15}/>{kind.toUpperCase()}</a>)}
  </div>
}
