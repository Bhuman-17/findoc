"""Secret-free optional integration probe; no model calls or private source output."""
import argparse
import json
from app.core.settings import settings
from app.skills.registry import catalog


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--live-news', metavar='SYMBOL', help='Explicitly invoke existing Tavily adapter once')
    args=parser.parse_args()
    result={'skills': [{'id': s['id'], 'version': s['version'], 'available': s['available']} for s in catalog()],
            'tavily_configured': bool(settings.tavily_api_key)}
    if args.live_news:
        from app.data.web_research import search_company
        news=search_company(args.live_news, fresh=True)
        result['live_news']={k: news.get(k) for k in ('attempted','available','http_status','provider_request_made','articles_retrieved','reason')}
        result['live_news']['source_count']=len(news.get('sources',[]))
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
