/** Presentation uses the evidence ledger and actual audit checks, never prose numbers. */
const patterns = [
  ['revenue_growth', /revenue growth|growth of (?:revenue|sales)/i],
  ['gross_margin', /gross margin/i], ['operating_margin', /(?:operating|ebit) margin/i],
  ['net_margin', /net (?:profit )?margin/i], ['free_cash_flow', /free cash flow|\bfcf\b/i],
  ['net_income', /net income|net profit/i], ['ebit', /\bebit\b|operating income|operating profit/i],
  ['revenue', /\brevenues?\b|total revenue|\bsales\b/i],
];
export function evidenceMetric(name='') {
  return patterns.find(([,rx])=>rx.test(name))?.[0] || null;
}
export function evidenceStatus(payload) {
  if (!payload) return {tone:'neutral',label:'Checks unavailable'};
  if (payload.error) return {tone:'error',label:'Analysis failed'};
  if (payload.handoff) return {tone:'warning',label:'Expert review requested'};
  if (payload.route==='GUARDRAIL') return {tone:'warning',label:'Request outside FinDoc scope'};
  if (payload.route==='CHAT') return {tone:'neutral',label:payload.audit?.route_reason==='Source boundary clarification'?'Clarification needed':'Ready to help'};
  if (payload.route==='ACTION') return payload.artifact?.artifactId
    ? {tone:'neutral',label:'Artifact saved'} : {tone:'warning',label:'Artifact not saved'};
  const audit=payload.audit || {};
  if (audit.mcp_available===false && payload.route==='MCP') return {tone:'warning',label:'Market source unavailable'};
  if (audit.limitations?.length) return {tone:'warning',label:'Missing calculation inputs'};
  // Front door general-knowledge answers use no live data or documents by design.
  // Greetings and small talk get the same light badge as other chat replies.
  if (audit.agent?.answer_kind==='conversation') return {tone:'neutral',label:'Ready to help'};
  if (audit.agent?.answer_kind==='general-knowledge') return {tone:'neutral',label:'General explanation · no live data'};
  const numeric=audit.numeric_verification?.verified, citations=audit.citation_verification?.verified;
  if (numeric===false || citations===false) return {tone:'warning',label:'Checks need review'};
  const evaluation=audit.evaluation;
  // Background judge: scored after delivery, so its absence here is expected, not a failure.
  if (evaluation?.judge_available===false && evaluation?.judge_mode!=='background') return {tone:'warning',label:'Quality evaluation unavailable'};
  if (evaluation?.judge_available && ((evaluation.faithfulness ?? 1)<(evaluation.faithfulness_target ?? 0) || (evaluation.answer_relevance ?? 1)<(evaluation.answer_relevance_target ?? 0)))
    return {tone:'warning',label:'Evidence quality needs review'};
  const sourced=Boolean(payload.evidence?.length || payload.citations?.length);
  if (numeric===true && citations===true && sourced) return {tone:'success',label:'Checks passed'};
  return {tone:'neutral',label:sourced?'Sources attached · checks incomplete':'Supporting evidence unavailable'};
}
export function answerFigures(payload) {
  if (!payload || ['CHAT','GUARDRAIL'].includes(payload.route) || payload.audit?.limitations?.length) return [];
  const audit=payload.audit || {}, context=audit.financial_context;
  let metrics=context?.metric_ids;
  if (!metrics?.length) {
    const query=audit.resolved_query || audit.original_query || '';
    metrics=patterns.filter(([,rx])=>rx.test(query)).map(([id])=>id);
    if(metrics.includes('revenue_growth')) metrics=metrics.filter(id=>id!=='revenue');
  }
  if (!metrics?.length) return [];
  const years=context?.years || [], ids=context?.document_ids || [];
  const seen=new Set();
  return (payload.evidence || []).filter(item=>{
    if (!item?.display_value || String(item.display_value).length>32 || !metrics.includes(evidenceMetric(item.metric))) return false;
    if (ids.length && !ids.includes(item.document_id)) return false;
    const periods=[...String(item.period || '').matchAll(/\b(?:FY\s*)?(20\d{2})\b/gi)].map(m=>Number(m[1]));
    if (years.length && (!periods.length || periods.some(y=>!years.includes(y)))) return false;
    const key=[item.document_id,item.metric,item.period].join('|');
    if(seen.has(key)) return false;
    seen.add(key); return true;
  }).slice(0,4).map(item=>({label:item.metric,value:item.display_value,period:item.period,
    entity:audit.document_labels?.[item.document_id]}));
}
