"""Public-only search subjects. User prose and private context never become queries."""
TOPICS = {
    'energy_india': {'name':'Indian renewable energy industry','query':'India renewable energy stocks Suzlon Tata Power Adani Green latest financial news',
        'terms':r'\b(?:renewab\w*|solar|wind|Suzlon|Tata Power|Adani Green)\b','region_terms':r'\b(?:India|Indian|Suzlon|Tata Power|Adani Green)\b'},
    'technology_us': {'name':'US technology industry','query':'United States semiconductor technology software industry financial earnings news','terms':r'\b(?:United States|US|U\.S\.|Wall Street|Nasdaq|semiconductor|technology)\b'},
    'global': {'name':'Global financial markets', 'query':'latest global financial markets economy central banks inflation business news', 'terms':r'\b(?:econom\w*|financ\w*|market\w*|inflation|rates?|stocks?|bonds?|trade|bank\w*)\b'},
    'india': {'name':'Indian financial markets', 'query':'India latest financial markets economy RBI inflation business news', 'terms':r'\b(?:India|Indian|RBI|Nifty|Sensex)\b'},
    'us': {'name':'US financial markets', 'query':'United States latest financial markets Federal Reserve economy inflation news', 'terms':r'\b(?:United States|US|U\.S\.|Fed|Federal Reserve|Wall Street)\b'},
    'economy': {'name':'Global economy and central banks', 'query':'latest global economy inflation central banks interest rates GDP news', 'terms':r'\b(?:econom\w*|inflation|central bank\w*|interest rates?|GDP)\b'},
    'banking': {'name':'Banking and financial services', 'query':'latest banking financial services sector industry news', 'terms':r'\b(?:banks?|banking|financial services|lending|credit)\b'},
    'energy': {'name':'Energy industry', 'query':'latest energy industry oil gas renewable power financial business news', 'terms':r'\b(?:energy|oil|gas|renewab\w*|power|electricity)\b'},
    'technology': {'name':'Technology industry', 'query':'latest technology semiconductor software industry financial earnings news', 'terms':r'\b(?:technolog\w*|semiconductor\w*|software|chips?|AI|earnings)\b'},
    'healthcare': {'name':'Healthcare industry', 'query':'latest pharmaceutical healthcare industry financial business news', 'terms':r'\b(?:pharma\w*|health\w*|drug\w*|biotech\w*)\b'},
}
TOPICS['economy_india']={'name':'Indian economy','query':'India economy RBI repo rate inflation GDP rupee latest news',
    'terms':r'\b(?:India|Indian|RBI|inflation|GDP|rupee|repo|fiscal)\b'}
TOPICS['companies_india']={'name':'Indian companies','query':'Indian listed company quarterly results announcement acquisition deal NSE latest news',
    'terms':r'\b(?:results?|profit|revenue|quarter|Q[1-4]|acquisition|deal|order|NSE|BSE)\b'}
TOPICS['global']['primary_terms']=r'\b(?:global markets?|financial markets?|stock markets?|central banks?|federal reserve|inflation|interest rates?|bonds?|yields?|Wall Street|monetary|GDP|econom\w*)\b'
TOPICS['energy_india']['primary_terms']=r'\b(?:renewab\w*|solar|wind|Suzlon|Tata Power|Adani Green|clean energy)\b'
TOPICS['technology_us'].update(primary_terms=r'\b(?:technolog\w*|semiconductor\w*|software|chips?|cloud|AI)\b',
    region_terms=r'\b(?:United States|US|U\.S\.|Wall Street|Nasdaq|NYSE|American)\b',
    foreign_headline=r'^(?:Global Market:\s*)?(?:Japan|China|Hong Kong|Nikkei|Shanghai)\b')
TOPICS['us']['foreign_headline']=TOPICS['technology_us']['foreign_headline']
# This is a news identity only: it does not extend the Board's investment universe.
NEWS_ISSUERS = {'MOTILALOFS': {'name':'Motilal Oswal Financial Services Limited',
    'aliases':('Motilal Oswal','MOFSL','MOTILALOFS'),
    'official_hosts':('www.motilaloswalgroup.com','www.motilaloswal.com')}}
