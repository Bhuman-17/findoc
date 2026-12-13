import { BarChart3, Bookmark, BookmarkCheck, FileSearch, Trash2 } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { openDocument } from '../services/api';
const colors=['#6f9bff','#34d9c4','#be9bff','#f0ba67','#f88e9b','#75c8ee','#c2d47a','#d69bdb'];
const number=value=>Number(value).toLocaleString(undefined,{notation:'compact',maximumFractionDigits:2});

/** Validated server widget. No eval, JS payloads, unsourced browser-side numbers. */
export default function FinArtifact({artifact,onPin,onDelete}) {
  if (!artifact) return null;
  const payload=artifact.payload||{};
  const Chart=payload.kind==='bar'?BarChart:LineChart;
  const Series=payload.kind==='bar'?Bar:Line;
  const series=payload.series?.length?payload.series:[{key:'value',label:payload.metricId}];
  const sources=[...new Map((payload.sources||[]).filter(x=>x.documentId).map(x=>[`${x.documentId}:${x.page}`,x])).values()];
  return <article className="fin-artifact" aria-label={artifact.title}>
    <header className="fin-artifact-header"><strong><BarChart3 size={16}/>{artifact.title}</strong><div>
      {onPin && <button onClick={()=>onPin(artifact)} title={artifact.pinned?'Unpin from Dashboard':'Pin to Dashboard'}>{artifact.pinned?<BookmarkCheck size={16}/>:<Bookmark size={16}/>} {artifact.pinned?'Pinned':'Pin'}</button>}
      {onDelete && <button onClick={()=>onDelete(artifact)} aria-label={`Delete ${artifact.title}`}><Trash2 size={15}/></button>}
    </div></header>
    {['line','bar'].includes(payload.kind) && <ResponsiveContainer width="100%" height={250}>
      <Chart data={payload.data||[]} margin={{top:10,right:18,bottom:12,left:10}}>
        <CartesianGrid stroke="var(--fd-border)" strokeDasharray="3 3" vertical={false}/>
        <XAxis dataKey="period" tick={{fill:'var(--fd-muted)',fontSize:12}}/>
        <YAxis tickFormatter={v=>`${number(v)}${payload.unit==='%'?'%':''}`} tick={{fill:'var(--fd-muted)',fontSize:12}}/>
        <Tooltip formatter={(v,name)=>[`${number(v)} ${payload.unit||''}`,name]} contentStyle={{background:'var(--fd-panel)',color:'var(--fd-text)',border:'1px solid var(--fd-border)'}}/>
        {series.length>1 && <Legend/>}
        {series.map((s,i)=><Series key={s.key} type="linear" name={s.label} fill={colors[i%colors.length]} dataKey={s.key} stroke={colors[i%colors.length]} strokeWidth={3} connectNulls={false} isAnimationActive={false}/>)}
      </Chart>
    </ResponsiveContainer>}
    {payload.showGrowth && <div className="fin-artifact-table-wrap"><table aria-label="Year-over-year growth"><thead><tr><th>Year</th>{series.map(s=><th key={s.key}>{series.length>1?s.label+' ':''}YoY growth</th>)}</tr></thead><tbody>{(payload.data||[]).map(p=><tr key={p.period}><td>{p.period}</td>{series.map(s=>{const v=p[s.key==='value'?'yoyGrowth':s.key+'_yoy'];return <td key={s.key}>{v==null?'Not available':`${Number(v).toFixed(2)}%`}</td>})}</tr>)}</tbody></table></div>}
    {payload.kind==='table' && <div className="fin-artifact-table-wrap"><table className="fin-artifact-table"><thead><tr>{(payload.columns||[]).map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{(payload.rows||[]).map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v==null?'—':String(v)}</td>)}</tr>)}</tbody></table></div>}
    <footer className="fin-artifact-provenance"><span>{payload.scope||'Reported scope'} · {payload.unit||'as reported'} · {payload.definition||payload.metricId}{payload.growth?' · Derived YoY':''}</span>
      {sources.map((source,i)=><button key={`${source.documentId}:${source.page}`} title={source.filename||source.documentId} onClick={()=>openDocument(source.documentId,source.page).catch(e=>alert(e.message))}><FileSearch size={13}/> {payload.series?.find(s=>s.documentId===source.documentId)?.label||'Source'}{source.page?` · p.${source.page}`:''}</button>)}
    </footer>
  </article>;
}
