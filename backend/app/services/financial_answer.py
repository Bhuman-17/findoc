"""Question-sized financial answers selected from the governed report ledger.

No retrieval, forecasts or financial arithmetic belongs here. Reported cells,
derived metrics and their input/source identities remain separate.
"""
import re

ANSWER_VERSION='financial-answer/1.1.0'


def source_identity(source):
    return (source.get('url') or source.get('documentId'),source.get('page'))


def citation_sources(report):
    seen=set();result=[]
    for source in report.get('sources',[]):
        key=source_identity(source)
        if key[0] and key not in seen:seen.add(key);result.append(source)
    return result


def citations(evidence,report):
    index={source_identity(s):i for i,s in enumerate(citation_sources(report),1)}
    return ' '.join(dict.fromkeys(f'[P{index[source_identity(e)]}]' for e in evidence if source_identity(e) in index))


def _number(value):
    return f'{value:,.2f}'.rstrip('0').rstrip('.')


def _named_entities(query,entities):
    names=[]
    for entity in entities:
        alias=re.sub(r'\s+(?:(?:group|company|limited|ltd|corporation|corp|inc|plc|ag)\.?\s*)+$','',entity,flags=re.I).strip()
        if any(re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',query,re.I) for name in (entity,alias) if name):names.append(entity)
    if names and re.search(r'\bcompare\b',query,re.I) and re.search(r'\b(?:that|this|it|their|both)\b',query,re.I):
        return entities  # The report already contains the resolved, authorized pair.
    return names or entities


def assemble_answer(query,report):
    rows=[r for r in report.get('kpis',[]) if r.get('scope')!='market_reference']
    if not rows:return None
    q=query.lower();entities=_named_entities(query,list(dict.fromkeys(r['entity'] for r in rows)))
    rows=[r for r in rows if r['entity'] in entities]
    # A company-level question uses consolidated accounts when available.
    # Segment records remain in the report ledger, without crowding a group
    # comparison or masquerading as an additional group revenue observation.
    consolidated=set()
    if not re.search(r'\b(?:segment|automotive|mobility|industrial|motorcycles?|cars)\b',q):
        consolidated={r['entity'] for r in rows if r.get('scope')=='consolidated'}
        rows=[r for r in rows if r['entity'] not in consolidated or r.get('scope')=='consolidated']
    periods=set('FY'+y for y in re.findall(r'\b(?:FY\s*)?(20\d{2})\b',query,re.I))
    if periods:rows=[r for r in rows if r['period'] in periods]
    else:
        # A comparison uses a common annual period, rather than each issuer's
        # independently latest year. Nonannual records are never annualized.
        annual=[{r['period'] for r in rows if r['entity']==e and re.fullmatch(r'FY20\d{2}',r['period'])} for e in entities]
        common=set.intersection(*annual) if annual and all(annual) else set()
        if common:rows=[r for r in rows if r['period']==max(common)]
    ratios=[m for section in report.get('financial_analysis',[]) if section.get('skill_id')=='statement-ratios' for m in section.get('metrics',[])
        if m['entity'] in entities and (not periods or m['period'] in periods)
        and (m['entity'] not in consolidated or m.get('scope')=='consolidated')]
    if not periods and ratios:
        latest=max((r['period'] for r in rows),default=None)
        if latest:ratios=[m for m in ratios if m['period']==latest]
    def ratio_line(metric):
        source=citations(metric.get('evidence',[]),report)
        periods=sorted(set(v['period'] for v in metric.get('inputs',[])))
        basis='; '+ ' to '.join(periods) if len(periods)>1 else ''
        return f"{metric['entity']} ({metric['scope']}, {metric['period']}): {metric['metric']} {metric['value']:.2f} {metric['unit']} (Derived{basis}). {source}"
    def fact_line(row):
        status='Derived' if row.get('status')=='derived' else 'Reported'
        return f"{row['entity']} ({row['scope']}, {row['period']}): {row['metric']} {_number(row['value'])} {row['unit']} ({status}). {citations(row['evidence'],report)}"
    def missing(metric):
        references=citations([e for r in rows for e in r.get('evidence',[])],report)
        scope='; '.join(dict.fromkeys(f"{r['entity']} ({r['period']}, {r['scope']})" for r in rows))
        reviewed=f' Reviewed extracted scope: {scope}. {references}' if references else ''
        return f"{metric} is not extracted/verified for the requested company, period and accounting scope in this evidence.{reviewed} This is not proof that the original filing does not disclose it."
    detailed=bool(re.search(r'\b(?:analy[sz]e|assess|assessment|summary|summari[sz]e|committee|better investment|risks?)\b',q))
    formulas=bool(re.search(r'\b(?:calculate|formula|inputs?|using|divided)\b',q))
    ratio_terms=[]
    for pattern,terms in [
        (r'\b(?:net (?:profit|income) margins?)\b',['Net profit margin']),
        (r'\b(?:ebit|operating) margins?\b',['EBIT margin']),
        (r'\b(?:cash conversion|cfo\s*/\s*(?:net income|profit))\b',['Cash conversion']),
        (r'\b(?:return on (?:average )?assets|roa)\b',['Return on average assets']),
        (r'\b(?:return on (?:average )?equity|roe)\b',['Return on average equity']),
        (r'\b(?:accruals?|earnings quality)\b',['Accruals','Cash conversion','Receivables growth']),
        (r'\b(?:current ratio|liquidity)\b',['Current ratio']),
        (r'\b(?:leverage|debt\s*/\s*equity)\b',['Debt / equity']),
    ]:
        if re.search(pattern,q):ratio_terms.extend(terms)
    if not ratio_terms and re.search(r'\b(?:profitability|margins?)\b',q):ratio_terms=['Net profit margin','EBIT margin']
    if re.search(r'\brevenue\b',q) and re.search(r'\b(?:growth|change|changed)\b',q):ratio_terms=['Revenue growth']
    if ratio_terms and (re.search(r'\b(?:eps|earnings per share)\b',q) or
            re.search(r'\b(?:cash generation|cash flow|cfo)\b',q) and 'Cash conversion' not in ratio_terms or
            not formulas and re.search(r'\brevenue\b',q)):
        detailed=True
    if ratio_terms and not detailed:
        chosen=[m for m in ratios if any(m['metric'].startswith(t) for t in ratio_terms)]
        lines=[ratio_line(m) for m in chosen[:6]]
        if formulas:
            lines.extend(m['entity']+' — Formula: '+m['formula']+'. Inputs: '+', '.join(f"{v['metricId']} {_number(v['value'])} {v['unit']} ({v['period']})" for v in m['inputs'])+'.' for m in chosen[:6])
        if not chosen:return missing(', '.join(ratio_terms))
        if re.search(r'\b(?:caus\w*|why|driver\w*)\b',q):lines.append('These figures describe profitability but do not establish its causes. Pricing, volume, mix and cost disclosures are needed before attributing the movement.')
        return '\n\n'.join(lines)
    metrics=[]
    for name,pattern in [
        ('Operating Cash Flow',r'\b(?:operating cash flow|cash generation|cash from operating|cfo|ocf)\b'),
        ('Cash and Cash Equivalents',r'\bcash and cash equivalents\b'),
        ('Capital Expenditure',r'\b(?:capital expenditure|capex)\b'),('Gross Debt',r'\bgross debt\b'),
        ('Total Debt',r'\btotal debt\b'),('Total Assets',r'\btotal assets\b'),('Total Equity',r'\btotal equity\b'),
        ('Net Income',r'\b(?:net income|net profit|profit after tax)\b'),('EBIT',r'\bebit\b'),
        ('Total Revenue',r'\b(?:revenue|turnover|sales)\b'),('EPS',r'\b(?:eps|earnings per share)\b'),
    ]:
        if re.search(pattern,q):metrics.append(name)
    explicit_metrics=list(metrics)
    if detailed:
        metrics=list(dict.fromkeys(metrics+['Total Revenue','Net Income','Operating Cash Flow','Gross Debt','Total Debt']))
    if not metrics:return None
    from app.investment.report import _category
    def requested_metric(row):
        # Reuse the report's existing semantic categories. Preserve each
        # original label/definition; never collapse gross/total debt or income.
        return row['metric'] in metrics or ('Total Revenue' in metrics and _category(row['metric'])=='revenue') or ('Net Income' in metrics and _category(row['metric'])=='profit')
    chosen=[r for r in rows if requested_metric(r)]
    if not chosen:return missing(', '.join(metrics))
    if len(chosen)<=3 and not detailed:
        answer='\n\n'.join(fact_line(r) for r in chosen)
    else:
        answer='The following reported accounts use the displayed company, period, currency and scope.\n\n'
        answer+='| Company | Metric | Period / scope | Value | Source |\n|---|---|---|---|---|\n'
        answer+='\n'.join(f"| {r['entity']} | {r['metric']} | {r['period']} / {r['scope']} | {_number(r['value'])} {r['unit']} | {citations(r['evidence'],report)} |" for r in chosen[:12])
    if detailed:
        selected=[m for entity in entities for m in ratios if m['entity']==entity and
            (m['metric'] in ('Net profit margin','Cash conversion (CFO / net income)','Revenue growth') or any(m['metric'].startswith(t) for t in ratio_terms))]
        answer+='\n\n'+'\n\n'.join(ratio_line(m) for m in selected[:15])
        if formulas:
            requested=[m for m in selected if not ratio_terms or any(m['metric'].startswith(t) for t in ratio_terms)]
            answer+='\n\n'+'\n\n'.join('Formula: '+m['formula']+'. Inputs: '+', '.join(f"{v['metricId']} {_number(v['value'])} {v['unit']} ({v['period']})" for v in m['inputs'])+'.' for m in requested[:10])
        from app.services.financial_insights import statement_insights
        insights=statement_insights(report,entities=entities,periods={r['period'] for r in rows})
        if insights:answer+='\n\nFinancial reading:\n\n'+'\n\n'.join(i['text'] for i in insights)
        else:answer+='\n\nCash generation and accounting profit measure different outcomes. Review the cash-flow reconciliation before attributing the movement.'
    for entity in entities:
        for metric in explicit_metrics:
            present=any(r['entity']==entity and (r['metric']==metric or metric=='Total Revenue' and _category(r['metric'])=='revenue' or metric=='Net Income' and _category(r['metric'])=='profit') for r in rows)
            if not present:answer+=f'\n\n{entity}: {metric} is not extracted/verified for the requested period and scope; it was not inferred from other metrics.'
    if re.search(r'\b(?:investment|committee|risks?)\b',q):
        answer+='\n\nInvestment assessment: these accounts do not establish valuation or personal suitability. Compare the current price with a sourced valuation and review debt, liquidity and operating risk before forming an investment conclusion.'
    if re.search(r'\b(?:three|3)[- ]year',q):
        available={r['period'] for r in report.get('kpis',[]) if r['entity'] in entities and re.fullmatch(r'FY20\d{2}',r['period'])}
        if len(available)<3:answer+='\n\nOnly two or fewer annual periods are evidenced; a full three-year trend is not established. No missing period was filled.'
    gaps=report.get('assessment',{}).get('material_gaps',[])
    if gaps:answer+='\n\nEvidence limits: '+' '.join(gaps[:3])
    return answer
