"""Shared public financial-news reports; no model or statement/price prerequisites."""
from app.data.news_topics import TOPICS, NEWS_ISSUERS
from app.data.news_quality import enrich_article,concise_excerpt,display_date
from app.investment.report import FinancialReport, EvidenceAssessment


def public_news_report(intent: dict, *, provider='auto') -> dict:
    kind=intent['kind']
    if kind=='company':
        from app.services.financial_intelligence import company_news
        return company_news(intent['symbols']) if provider=='auto' else company_news(intent['symbols'],provider=provider)
    if kind=='clarify':
        return {'answer':intent['answer'],'research_kind':'news-clarification','available':False,
            'news_subject':{'kind':'issuer','key':'MOTILALOFS'}}
    key=intent['key']
    search_key=key+'_'+intent['region'] if kind=='topic' and intent.get('region') and key+'_'+intent['region'] in TOPICS else key
    subjects=TOPICS if kind=='topic' else NEWS_ISSUERS if kind=='issuer' else {}
    if key not in subjects:raise ValueError('Unknown approved public-news subject')
    from app.data.web_research import search_company
    subject=subjects[search_key]
    search=search_company(search_key,'topic' if kind=='topic' else 'news') if provider=='auto' else search_company(search_key,'topic' if kind=='topic' else 'news',provider=provider)
    articles=[];seen=set();gaps=[]
    for source in search.get('sources',[]):
        article=enrich_article(key,subject['name'],source,official_hosts=subject.get('official_hosts',()))
        if kind=='topic':
            article['subject']=subject['name']
            article['symbol']=subject['name']
            article['symbols']=[]
            article['excerpt']=source.get('excerpt','')[:450]
            from app.data.news_quality import financial_relevance
            article['financial_relevance']=financial_relevance(article)
            if article.get('age_days') is not None and article['age_days']>7:
                article['recency']='older_context'
                article['date_limitation']='This page is outside the requested week; it is dated context, not a current headline.'
        if article['source_id'] in seen:continue
        seen.add(article['source_id']);articles.append(article)
        if article['date_limitation']:gaps.append(article['date_limitation'])
    articles.sort(key=lambda a:({'recent':0,'unverified':2,'older_context':3,'future_metadata':4}[a['recency']],a['age_days'] if a.get('age_days') is not None and a['age_days']>=0 else 9999))
    if not articles:gaps.append(search.get('reason') or 'Original publisher pages could not be verified. Search discovery alone is not verified news.')
    dated=[a for a in articles if a['recency']=='recent']
    conclusion=(subject['name']+': '+('the following dated developments were retrieved from original publishers.' if dated else
        'current dated developments were not established in this attempt.'))
    if articles:
        conclusion+='\n\n'+'\n\n'.join(f"- {a['title']} — {display_date(a.get('publication_date')) or 'date unverified'}. {concise_excerpt(a['excerpt'])} [P{i}]" for i,a in enumerate(articles[:3],1))
        considerations=list(dict.fromkeys(a['financial_relevance'] for a in articles[:3]))
        conclusion+='\n\nWhat to watch: '+' '.join(considerations[:2])
    else:conclusion+=' '+gaps[0]+' This does not establish that there is no news. Try again later or choose a narrower financial topic.'
    conclusion+='\n\nPublisher narrative is separate from audited accounts. No stock recommendation, financial calculation or Investment Board evaluation was run.'
    report=FinancialReport(conclusion=conclusion,news=articles,
        sources=[{'url':a['url'],'source':a['title'],'source_type':'PUBLIC_NEWS'} for a in articles],
        assessment=EvidenceAssessment(execution='verified',evidence='limited' if gaps or not dated else 'sufficient_for_scoped_research',
            material_gaps=list(dict.fromkeys(gaps)),meaning='Public news retrieval only; market rates and financial statements were not requested.',
            disclosures=['Article dates come from original publisher metadata; search timestamps do not establish publication dates.',
                'Financial impact is conditional context, not quantified causality or independently verified financial figures.']))
    return {'available':bool(articles),'answer':conclusion,'financial_report':report.model_dump(),
        'web_search':search,'news_subject':{'kind':kind,'key':key,**({'region':intent['region']} if intent.get('region') else {})},'research_kind':'news'}
