/** Strict intent/target planner. Missing metrics produce a question, not a guessed ROE. */
const METRIC_PATTERNS = [
  ['gross_margin', /\bgross\s+margin\b/i],
  ['operating_margin', /\b(operating|ebit)\s+margin\b/i],
  ['free_cash_flow', /\b(free\s+cash\s+flow|fcf)\b/i],
  ['net_income', /\b(net\s+(income|profit)|net earnings)\b/i],
  ['ebit', /\bebit\b(?!\s+margin)/i],
  ['operating_income', /\boperating\s+(income|profit)\b/i],
  ['revenue_growth', /\b(revenue|sales)\s+growth\b|\bgrowth\s+of\s+(revenue|sales)\b/i],
  ['revenue', /\b(revenues?|turnover|sales)\b/i],
];
export function metricsFromText(query) {
  let matches=METRIC_PATTERNS.map(([id,regex])=>({id,match:regex.exec(query)})).filter(x=>x.match).sort((a,b)=>a.match.index-b.match.index).map(x=>x.id);
  if(matches.includes('revenue_growth'))matches=matches.filter(id=>id!=='revenue');
  if(matches.includes('operating_margin'))matches=matches.filter(id=>id!=='ebit');
  return matches;
}
export function metricFromText(query) {
  return METRIC_PATTERNS.find(([,regex]) => regex.test(query))?.[0] || null;
}
export function planFinAction(query, {documents=[], selectedDocumentId='', selectedFinMetric=null, questionScope='AUTO', previousArtifact=null, financialContext=null}={}) {
  const text=String(query||'').trim();
  if (/^(?:explain|describe|summari[sz]e|why|what|how|tell me)\b/i.test(text)) return null;
  // Questions ABOUT a chart are read-only. Only explicit action verbs create artifacts.
  const chartNoun=/\b(chart|graph|plot|visuali[sz]e)\b/i.test(text);
  const actionVerb=/\b(create|make|generate|show|draw|convert|change|turn|add|pin|save|rename)\b/i.test(text);
  const makeChart=chartNoun && (actionVerb || /^\s*(?:please\s+)?(?:chart|graph|plot|visuali[sz]e)\b/i.test(text));
  // A share-price chart is a chat answer (quote + price history), not a report-metric artifact
  // (live run 2026-11-12: "Show me the chart ... ups and downs of TMPV shares" asked which metric to use).
  if (makeChart && !metricsFromText(text).length && /\b(shares?|stocks?|prices?|ups and downs|trading|quote|nav)\b/i.test(text)) return null;
  // Market data (indices, commodities, FX, closing figures) and follow-ups to a market answer are chat
  // answers too (live run 2026-11-12: "Show Sensex chart" / "show that as a table" asked for a metric).
  const MARKET = /\b(sensex|nifty|bank nifty|vix|index|indices|s&p|nasdaq|dow|gold|silver|crude|brent|usd|inr|rupee|dollar|closing|closes|close|daily|history|historical|trend|progress|performance|movement)\b/i;
  if (!metricsFromText(text).length && !selectedFinMetric && !financialContext?.metric_ids?.length && !/\b(kpi|metric)\b/i.test(text)
      && (MARKET.test(text) || (/\b(that|it|this)\b/i.test(text) && !previousArtifact)) && /\b(chart|graph|plot|table|tabular)\b/i.test(text)) return null;
  const previousId=previousArtifact?.artifactId;
  const restricted=questionScope==='CURRENT' && previousArtifact?.documentIds?.some(id=>id!==selectedDocumentId);
  const quotedTitle=text.match(/["“]([^"”]+)["”]/)?.[1];
  if (/\b(pin|rename|unpin)\b/i.test(text) && chartNoun) {
    if (!previousId) return {clarification:'Create or open the chart you want to update first.'};
    if (restricted) return {clarification:'Selected Only excludes this chart. Select its source report first.'};
    return {action_type:/\bunpin\b/i.test(text)?'unpin_dashboard_widget':/\bpin\b/i.test(text)?'pin_dashboard_widget':'rename_widget',artifact_id:previousId,...(quotedTitle?{title:quotedTitle}:{})};
  }
  const convert=text.match(/\b(?:convert|change|turn|make)\b.{0,50}\b(bar|line)\s+chart\b/i);
  if (convert) {
    if (!previousId) return {clarification:'Create or open a sourced chart before changing its presentation.'};
    if (restricted) return {clarification:'Selected Only excludes this chart. Select its source report first.'};
    return {action_type:'set_chart_type',artifact_id:previousId,chart_kind:convert[1].toLowerCase(),show_growth:/year.over.year|yoy|growth percentages/i.test(text)};
  }
  const makeTable=actionVerb && /\b(table|tabular)\b/i.test(text);
  if (!makeChart && !makeTable) return null;
  const selectedMetric=metricFromText(selectedFinMetric?.metric||'');
  const requestedMetrics=metricsFromText(text);
  const requestedMetric=requestedMetrics[0];
  if(requestedMetrics.length>1 && makeChart) return {clarification:'Choose one metric for this chart, or request a table to compare several metrics with their own units.'};
  const contextual=/\b(this|that|it|their|both|comparison)\b/i.test(text);
  const metricId=requestedMetric || (/(\b(this|that|it|selected)\b)/i.test(text) ? selectedMetric : null)
      || (/\b(that|it|this)\b/i.test(text) ? (previousArtifact?.payload?.growth && previousArtifact.payload.metricId==='revenue'?'revenue_growth':previousArtifact?.payload?.metricId) : null)
      || (contextual && financialContext?.metric_ids?.length===1 ? financialContext.metric_ids[0] : null);
  if (!metricId) return {clarification:'Which financial metric should I use: revenue, EBIT, net income, gross margin or free cash flow?'};
  const words=new Set((text.toLowerCase().match(/[a-z0-9]+/g)||[]));
  const generic=new Set(['the','group','ag','plc','inc','ltd','limited','corporation','company','holdings']);
  const named=documents.filter(d=>{
    const first=(d.company_name||'').toLowerCase().match(/[a-z0-9]+/g)?.find(t=>t.length>=3&&!generic.has(t));
    return first && words.has(first);
  });
  const authorized=new Set(documents.map(d=>d.document_id));
  const contextIds=(financialContext?.document_ids || []).filter(id=>authorized.has(id));
  const artifactIds=(previousArtifact?.documentIds || []).filter(id=>authorized.has(id));
  const documentIds=named.length ? named.map(d=>d.document_id)
    : contextual && contextIds.length ? contextIds
    : contextual && artifactIds.length ? artifactIds
    : [selectedDocumentId].filter(Boolean);
  if (questionScope==='CURRENT' && documentIds.some(id=>id!==selectedDocumentId))
    return {clarification:'Selected Only restricts analysis to the active report. Change your selected report or switch back to Smart Context.'};
  if (!documentIds.length) return {clarification:'Choose or upload a financial report to build an evidence-backed artifact.'};
  const years=[...new Set(Array.from(text.matchAll(/\b(?:FY\s*)?(20\d{2})\b/gi), match=>Number(match[1])))];
  const range=text.match(/(?:FY\s*)?(20\d{2})\s*(?:[-–—]|to)\s*(?:FY\s*)?(20\d{2})/i);
  if (range) {
    const a=Number(range[1]), b=Number(range[2]);
    if (b<a || b-a>20) return {clarification:'Please provide a valid fiscal year range (up to 20 years).'};
    years.splice(0,years.length,...Array.from({length:b-a+1},(_,i)=>a+i));
  }
  if (!years.length && contextual && financialContext?.years?.length) years.push(...financialContext.years);
  return {action_type:makeChart?'create_chart':'create_table',document_id:documentIds[0],document_ids:documentIds,
    metric_id:metricId==='revenue_growth'?'revenue':metricId,
    metric_ids:requestedMetrics.length>1?requestedMetrics:[],
    growth:metricId==='revenue_growth',chart_kind:/\bbar\b/i.test(text)?'bar':'line',years,...(/\b(?:three|3)[- ]year|last (?:three|3) (?:available )?(?:financial )?years/i.test(text)?{period_count:3}:{})};
}
