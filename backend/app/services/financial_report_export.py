"""PDF presentation of stored governed results; no recalculation or model calls."""
from html import escape


def report_flowables(report, styles):
    from reportlab.platypus import Paragraph,Spacer,Table,TableStyle
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    story=[]
    def display(value):
        return f'{value:,.3f}' if isinstance(value,float) else 'Unavailable' if value is None else str(value)
    def text(value,style='BodyText'):
        story.append(Paragraph(escape(str(value)).replace('\n','<br/>'),styles[style]))
    def table(headers,rows):
        if not rows:return
        cells=[[Paragraph(escape(display(c)),styles['BodyText']) for c in row] for row in [headers,*rows]]
        grid=Table(cells,repeatRows=1,hAlign='LEFT',colWidths=[(A4[0]-64)/len(headers)]*len(headers))
        grid.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e8eef5')),
            ('GRID',(0,0),(-1,-1),.25,colors.HexColor('#aab8c8')),('VALIGN',(0,0),(-1,-1),'TOP'),
            ('LEFTPADDING',(0,0),(-1,-1),6),('RIGHTPADDING',(0,0),(-1,-1),6)]))
        story.extend([grid,Spacer(1,8)])
    text('Structured financial research','Heading2')
    text('Displayed calculated numbers are rounded to three decimals; exact values and source inputs remain in the saved calculation ledger.')
    text(report.get('conclusion',''))
    v=report.get('valuation') or {}
    if v:
        text('DCF: explicit user assumptions','Heading3');text(v['input_classification'])
        unit=f"{v['currency']} {v['unit']}"
        table(['Measure','Calculated scenario value'],[[k,display(v[k])+' '+unit] for k in
            ('enterprise_value','equity_value','terminal_value','present_value_terminal')])
        text('Scenario value per actual share: '+str(v.get('value_per_share'))+' '+v['currency'])
        table(['Explicit assumption','User input'],[[k,str(value)] for k,value in v['assumptions'].items()])
        table(['Year','Revenue','FCFF','Discounted FCFF'],[[x[k] for k in ('year','revenue','fcff','present_value_fcff')] for x in v['annual_projection']])
        table(['WACC (%)','Terminal growth (%)','Enterprise value','Equity value'],[[x[k] for k in ('discount_rate_pct','terminal_growth_pct','enterprise_value','equity_value')] for x in v['sensitivity']])
        text(v['method'])
        for limitation in v.get('limitations',[]):text(limitation)
    p=report.get('portfolio_risk') or {}
    if p:
        text('Historical portfolio risk','Heading3')
        text(f"{', '.join(p['symbols'])}; {p['currency']}; {p['observations']} aligned weekly returns; {p['history_start']} to {p['as_of']}")
        text('Explicit assumptions: '+str(p['assumptions']))
        table(['Measure','Value'],[[k,p.get(k)] for k in ('historical_var_95_pct','expected_shortfall_95_pct','annualised_volatility_pct','maximum_drawdown_pct','last_contiguous_drawdown_pct','drawdown_observations','issuer_hhi','effective_issuer_count','sharpe_ratio')])
        text(p['method'])
        for limitation in p.get('limitations',[]):text(limitation)
    for analysis in report.get('financial_analysis',[]):
        text(analysis['skill_id'],'Heading3')
        rows=analysis['metrics']
        if len(rows)>100:text(f'Displaying the first 100 of {len(rows)} derived observations; full input ledger remains in the saved application report.')
        table(['Entity / scope / period','Measure / formula','Value / unit'],[
            [f"{m['entity']} / {m['scope']} / {m['period']}",m['metric']+'; '+m['formula'],str(m['value'])+' '+m['unit']] for m in rows[:100]])
        for m in rows[:100]:
            text(m['metric']+' inputs: '+'; '.join(str(x.get('metricId'))+' = '+str(x.get('value'))+' '+str(x.get('unit'))+' / '+str(x.get('period')) for x in m['inputs']))
    for news in report.get('news',[]):
        text(news['title'],'Heading3')
        text(str(news.get('publication_date') or 'Publication date unverified')+' / '+str(news.get('publisher','Original publisher')))
        text(news.get('financial_relevance',''));text(news['url'])
    for skill in report.get('skill_results',[]):
        text(f"{skill['skill_id']} v{skill['skill_version']}; status {skill['status']}",'Heading3')
        text('Calculation identity: '+skill.get('calculation_id','Legacy identity unavailable'))
        text('Retrieval fingerprint: '+skill['input_fingerprint']+'; trace: '+skill['trace_id'])
        for source in skill.get('evidence',[]):
            text('Evidence: '+str(source))
    for gap in report.get('assessment',{}).get('material_gaps',[]):text('Evidence gap: '+gap)
    return story
