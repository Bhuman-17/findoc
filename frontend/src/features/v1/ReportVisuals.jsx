// Report dashboard visuals (headline bars, calculated ratios, other figures, segment growth, trend across reports).
// Every value comes from GET /api/documents/{id}/metrics; reportVisuals.mjs says what is reported, calculated or derived.
import { useEffect, useMemo, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { getDocumentMetrics } from '../../services/api';
import { chartMotion } from './v1Data.mjs';
import { PageChip, useReducedMotion } from './V1Parts.jsx';
import { enough, headline, otherFigures, otherMoney, ratios, segmentCards, segmentGrowth, trendAcrossReports } from './reportVisuals.mjs';

const C = ['var(--pg-c1)', 'var(--pg-c2)', 'var(--pg-c3)', 'var(--pg-c4)', 'var(--pg-c5)', 'var(--pg-c6)'];
const AXIS = { fill: 'var(--a-muted, #8da0b9)', fontSize: 11 };
const TIP = { background: 'var(--a-panel, #0b1628)', border: '1px solid var(--a-line, #294b70)', borderRadius: 10, color: 'var(--a-text, #f2f6fc)' };
const crore = v => `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 1 })} cr`;
const Empty = () => <p className="v1-note">Not enough figures for a chart.</p>;

function Card({ title, note, children }) {
  return <section className="v1-card v1-visual"><h3 className="v1-card-title">{title}</h3>{note && <p className="v1-note">{note}</p>}{children}</section>;
}

function useMetrics(id) {
  const [state, setState] = useState({ loading: true, rows: [] });
  useEffect(() => {
    if (!id) return undefined;
    let live = true;
    getDocumentMetrics(id).then(rows => live && setState({ loading: false, rows: Array.isArray(rows) ? rows : [] }))
      .catch(() => live && setState({ loading: false, rows: [], error: true }));
    return () => { live = false; };
  }, [id]);
  return state;
}

export default function ReportVisuals({ doc, siblings = [], onOpenPage }) {
  const reduced = useReducedMotion();
  const own = useMetrics(doc?.document_id);
  const [others, setOthers] = useState([]);
  const sameCompany = useMemo(() => siblings.filter(d => d.document_id !== doc?.document_id && d.company_name && d.company_name === doc?.company_name).slice(0, 4),
    [siblings, doc?.document_id, doc?.company_name]);
  useEffect(() => {
    let live = true;
    Promise.allSettled(sameCompany.map(d => getDocumentMetrics(d.document_id))).then(r => {
      if (live) setOthers(r.map((x, i) => ({ doc: sameCompany[i], rows: x.status === 'fulfilled' && Array.isArray(x.value) ? x.value : [] })));
    });
    return () => { live = false; };
  }, [sameCompany]);
  if (own.loading) return <p className="v1-note" role="status">Loading charts…</p>;
  if (own.error) return null;
  const rows = own.rows;
  const heads = headline(rows), rat = ratios(rows), segs = segmentGrowth(rows), cards = segmentCards(rows);
  const other = [...otherMoney(rows), ...otherFigures(rows)];
  const label = d => d.display_name?.replace(d.company_name || '', '').trim() || d.filename;
  const trend = trendAcrossReports([{ company: doc.company_name, label: label(doc), documentId: doc.document_id, metrics: rows },
    ...others.map(o => ({ company: o.doc.company_name, label: label(o.doc), documentId: o.doc.document_id, metrics: o.rows }))]);
  const m = n => chartMotion({ reduced, points: n });
  const withPrior = heads.some(h => h.prior != null);
  return <div className="v1-visuals" aria-label="Report charts">
    <Card title="Headline figures (₹ crore)" note={withPrior ? 'Last year is derived from the growth % the report states; it is not a reported figure.' : 'As reported. Growth is shown only where the report states it.'}>
      {heads.length ? <>
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={heads} margin={{ top: 28, right: 8, left: 0, bottom: 4 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--a-line, rgba(135,154,164,.15))"/>
            <XAxis dataKey="name" tick={AXIS} axisLine={false} tickLine={false}/><YAxis tick={AXIS} axisLine={false} tickLine={false} width={56}/>
            <Tooltip contentStyle={TIP} formatter={(v, n) => [crore(v), n]}/>
            {withPrior && <Legend wrapperStyle={{ fontSize: 12 }}/>}
            {withPrior && <Bar dataKey="prior" name="Last year (derived)" fill="var(--pg-c4)" fillOpacity={0.55} radius={[4, 4, 0, 0]} {...m(heads.length)}/>}
            <Bar dataKey="value" name="This period (reported)" fill={C[0]} radius={[4, 4, 0, 0]} {...m(heads.length)}>
              <LabelList dataKey="growth" position="top" formatter={g => (g == null ? '' : `${g > 0 ? '+' : ''}${g}% YoY`)} style={{ fill: 'var(--a-text, #e6edf7)', fontSize: 11 }}/>
            </Bar>
          </BarChart>
        </ResponsiveContainer>
        <div className="v1-chips">{heads.map(h => <span key={h.name} className="v1-note">{h.name}: {crore(h.value)} <PageChip page={h.page} onOpen={onOpenPage}/></span>)}</div>
      </> : <Empty/>}
    </Card>
    <Card title="Margins (calculated)">
      {rat.length ? <div className="v1-keys">{rat.map(r => <div key={r.name} className="v1-key"><span className="v1-muted">{r.name}</span><strong>{r.value}%</strong>
        <span className="v1-muted" title={r.formula}>{r.note}</span></div>)}</div> : <Empty/>}
    </Card>
    <Card title="Segment growth (% YoY, as reported)">
      {enough(segs) ? <ResponsiveContainer width="100%" height={Math.max(180, segs.length * 30)}>
        <BarChart data={segs} layout="vertical" margin={{ top: 4, right: 44, left: 8, bottom: 4 }}>
          <XAxis type="number" tick={AXIS} axisLine={false} tickLine={false} unit="%"/>
          <YAxis type="category" dataKey="name" tick={AXIS} axisLine={false} tickLine={false} width={150}/>
          <Tooltip contentStyle={TIP} formatter={(v, _n, p) => [`${v}% (page ${p.payload.page ?? '—'})`, 'Revenue growth']}/>
          <Bar dataKey="value" radius={[0, 4, 4, 0]} {...m(segs.length)}
            onClick={p => p?.page != null && onOpenPage?.(p.page)}>
            {segs.map((s, i) => <Cell key={s.name} fill={s.value >= 0 ? C[i % 3] : 'var(--pg-c5)'} cursor={s.page != null ? 'pointer' : undefined}/>)}
            <LabelList dataKey="value" position="right" formatter={v => `${v}%`} style={{ fill: 'var(--a-text, #e6edf7)', fontSize: 11 }}/>
          </Bar>
        </BarChart>
      </ResponsiveContainer> : <Empty/>}
    </Card>
    {cards.length > 0 && <Card title="Business segments (as reported)">
      <div className="v1-keys">{cards.map(c => <div key={c.segment} className="v1-key"><strong className="v1-seg-name">{c.segment}</strong>
        {c.items.map(i => <div key={i.name} className="v1-row v1-between"><span className="v1-muted">{i.name}</span><span>{i.display} <PageChip page={i.page} onOpen={onOpenPage}/></span></div>)}</div>)}</div>
    </Card>}
    <Card title="Other figures in this report">
      {other.length ? <div className="v1-keys">{other.map(o => <div key={o.name} className="v1-key"><div className="v1-row v1-between"><span className="v1-muted">{o.name}</span>
        <PageChip page={o.page} onOpen={onOpenPage}/></div><strong>{o.display}</strong></div>)}</div> : <Empty/>}
    </Card>
    {trend && <Card title="Trend across reports (₹ crore)" note="One point per uploaded report of this company, each from its own page.">
      <ResponsiveContainer width="100%" height={220}>
        <LineChart data={trend.points} margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--a-line, rgba(135,154,164,.15))"/>
          <XAxis dataKey="report" tick={AXIS} axisLine={false} tickLine={false}/><YAxis tick={AXIS} axisLine={false} tickLine={false} width={56}/>
          <Tooltip contentStyle={TIP} formatter={(v, n, p) => [`${crore(v)} · page ${p.payload[`${n} page`] ?? '—'}`, n]}/><Legend wrapperStyle={{ fontSize: 12 }}/>
          {trend.metrics.map((k, i) => <Line key={k} dataKey={k} stroke={C[i]} strokeWidth={2} dot={{ r: 4 }} {...m(trend.points.length)}/>)}
        </LineChart>
      </ResponsiveContainer>
      <div className="v1-chips">{trend.points.map(p => <span key={p.documentId} className="v1-note">{p.report}: {trend.metrics.map(k => p[k] != null ? `${k} ${crore(p[k])} (p.${p[`${k} page`] ?? '—'})` : null).filter(Boolean).join(' · ')}</span>)}</div>
    </Card>}
  </div>;
}
