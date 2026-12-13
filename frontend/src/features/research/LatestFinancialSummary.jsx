/** Concise read-model delivery; all arithmetic stays in the governed backend. */
export default function LatestFinancialSummary({report,onOpen}) {
  const valuation=report.valuation, risk=report.portfolio_risk;
  const figures=valuation?.company
    ? [['Enterprise value',valuation.enterprise_value,`${valuation.currency} ${valuation.unit}`],['Equity value',valuation.equity_value,`${valuation.currency} ${valuation.unit}`]]
    : risk?.symbols
      ? [['Weekly historical VaR',risk.historical_var_95_pct,'%'],['Expected shortfall',risk.expected_shortfall_95_pct,'%'],['Annualised volatility',risk.annualised_volatility_pct,'%']]
      : (report.financial_analysis?.find(s=>s.skill_id==='statement-ratios')?.metrics||[]).slice(0,3).map(m=>[`${m.entity} · ${m.period} · ${m.metric}`,m.value,m.unit]);
  return <section className="analytics-summary" aria-label="Latest financial calculation">
    <strong>Latest financial calculation</strong><p>{report.conclusion}</p>
    <div className="analytics-summary-values">{figures.map(([label,value,unit])=><div key={label}><span>{label}</span><strong>{Number(value).toLocaleString(undefined,{maximumFractionDigits:3})} <small>{unit}</small></strong></div>)}</div>
    <small>{report.skill_results.map(s=>`${s.skill_id} v${s.skill_version} · ${s.status}`).join(' / ')}</small>
    <details><summary>Calculation identities</summary>{report.skill_results.map(s=><p key={s.skill_id}><b>{s.skill_id}</b><br/><code>{s.calculation_id}</code></p>)}</details>
    <button onClick={onOpen}>Open financial calculations</button>
  </section>;
}
