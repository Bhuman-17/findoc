"""Consistent, deterministic commodity intent used by routing and execution.

An explicit metal quote cannot be silently downgraded to a foreign-exchange
quote. The source of truth is the actual commodity provider, not a query guess.
"""
from __future__ import annotations

import re


_GOLD = re.compile(r"\b(?:gold|bullion|xau|precious[\s-]+metal(?:s)?)\b", re.I)
_PRICE = re.compile(r"\b(?:price|pricing|rate|rates|cost|worth|quote|spot|today|current|latest|now|trade|trading|market|ounce|oz|gram|grams|10\s*g|24\s*k|22\s*k|convert|conversion|how much)\b", re.I)


def is_gold_quote_request(query: str) -> bool:
    """Recognize gold *price* intent even with preposition typos like 'rate og gold'.

    A discussion of gold-miner earnings does not become a metal-price request.
    """
    q = query or ""
    return bool(_GOLD.search(q) and (_PRICE.search(q) or re.fullmatch(r"\s*(?:gold|xau|bullion)\s*[?.!]*\s*", q, flags=re.I)))


# Whole-message grammar accepts casual variants without swallowing financial questions.
def _social_text(query: str) -> str:
    text=re.sub(r"[^a-z0-9 ]+", "", (query or "").lower())
    text=" ".join(text.split())
    text=re.sub(r"^(?:hey|hi|hello)\s+(?:fin|findoc)\s+", "", text)
    return re.sub(r"(?:^|\s)(?:fin|findoc)$", "", text).strip()


def is_casual_greeting(query: str) -> bool:
    text=_social_text(query)
    unit=r"(?:h+i+|he+y+|hello|hiya|namaste|s+up|wa+s+u+p|what(?:s| is) (?:up|going on|happening)|how (?:are you(?: doing)?(?: today)?|r u|do you do|is it going)|hows it going|(?:good )?(?:morning|afternoon|evening)|(?:thanks|thank you|thankyou)(?: (?:fin|bro|buddy|so much|a lot))?|ok(?:ay)?|got it|cool|bye|goodbye|good night|see you|there|fin|findoc)"
    # "Hi. How are you?" / "hello there, good morning": any run of greeting words, nothing else.
    return bool(re.fullmatch(unit+r"(?: "+unit+r")*",text))


def casual_reply(query: str) -> str | None:
    if not is_casual_greeting(query):return None
    text=_social_text(query)
    if re.match(r"thank",text):return "You're welcome. Ask me another financial question whenever you're ready."
    if text in {'bye','goodbye','good night','see you'}:return 'See you later. Your saved analyses will be here when you return.'
    if text in {'ok','okay','got it','cool'}:return 'Got it. Let me know what you would like to explore next.'
    if re.search(r'(?:^| )(?:what|s+up|wa+s+u+p|how)',text):return "I'm here and ready to help. We can discuss a financial concept, research a company or continue an investment analysis."
    return "Hi! I can explain financial concepts, analyze reports or help research an investment. What would you like to explore?"


# Stable educational definitions need neither issuer documents nor a market feed.
# Match the complete subject so a company-specific lookup never becomes a definition.
_FINANCIAL_CONCEPTS = {
    'portfolio': ('portfolio', 'A portfolio is the collection of investments you own, such as shares, bonds and cash. Its performance depends on the combined results of those investments.'),
    'diversification': ('diversification', 'Diversification means spreading money across different investments. It can reduce dependence on one company or sector, but it cannot remove every risk or prevent all losses.'),
    'stock': ('share', 'A share, also called a stock, represents a small ownership stake in a company. Its market price can rise or fall. Some companies also pay shareholders part of their profits as dividends.'),
    'risk': ('investment risk', 'Investment risk is the possibility that an investment performs differently from what you expected, including losing money. Company problems, changing prices and difficulty selling can create different kinds of risk.'),
    'return': ('investment return', 'Investment return is the gain or loss on money invested, including income such as dividends. A historical return describes the past; an estimated future return is uncertain.'),
    'volatility': ('volatility', 'Volatility describes how much an investment price or return fluctuates. Larger swings mean higher measured volatility. It does not capture every risk, such as a company defaulting or being difficult to sell.'),
    'dividend': ('dividend', 'A dividend is a payment a company makes to its shareholders. It is often paid from profits, but the company can reduce or stop it; a dividend is not guaranteed income.'),
    'market cap': ('market capitalization', 'Market capitalization is the market value of a company shares: share price multiplied by the number of outstanding shares. It describes the size of its equity market value, rather than the cash needed to buy the entire business including debt.'),
    'pe ratio': ('price-to-earnings ratio', 'The price-to-earnings ratio compares a share price with earnings per share. It shows how much investors pay for each unit of earnings. A low ratio alone does not prove a stock is cheap, and losses can make the ratio unhelpful.'),
    'eps': ('earnings per share', 'Earnings per share is the profit attributable to ordinary shareholders divided by the relevant weighted average number of shares. It helps describe profit on a per-share basis; basic and diluted versions can differ.'),
    'revenue': ('revenue', 'Revenue is the money a business earns from selling its products or services before subtracting its expenses. It is different from profit, which remains after the relevant costs are deducted.'),
    'profit': ('profit', 'Profit is the amount remaining after the relevant expenses are deducted from income. Gross profit, operating profit and net profit subtract different sets of costs, so they should not be treated as the same measure.'),
    'profit margin': ('profit margin', 'A profit margin expresses a specified profit measure as a share of revenue. It helps explain how much of sales remains after the relevant costs. Always check whether the margin is gross, operating or net.'),
    'cash flow': ('cash flow', 'Cash flow is the movement of cash into and out of a business or investment. It differs from accounting profit because income and expenses can be recorded before cash actually changes hands.'),
    'balance sheet': ('balance sheet', 'A balance sheet shows what a company owns, what it owes and the shareholders remaining interest at a particular date. These are its assets, liabilities and equity.'),
    'compounding': ('compounding', 'Compounding means that gains or losses in later periods apply to the changing investment balance. Reinvested gains can themselves earn gains, but negative returns can also compound. Future stock returns are not fixed.'),
    'cagr': ('compound annual growth rate', 'The compound annual growth rate is the constant yearly rate that would connect a starting value to an ending value over a period. It summarizes the overall change and hides the ups and downs along the way.'),
    'asset allocation': ('asset allocation', 'Asset allocation means deciding how to divide investment money across types of assets, such as shares, bonds and cash. The appropriate mix depends on the investment goal, time period and ability to bear losses.'),
    'ipo': ('initial public offering', 'An initial public offering is a company first offer of its shares to the public. The offer price is not a promise of a future trading price. Read the offer documents and verify the issuer and listing details.'),
    'debt': ('debt', 'Debt is money borrowed that must be repaid under agreed terms, usually with interest. For a company, repayment obligations can continue even when business conditions worsen.'),
    'equity': ('equity', 'Equity represents ownership. In a company balance sheet, it is the residual interest after liabilities are subtracted from assets. A listed share market value can differ from its accounting equity.'),
    'bond': ('bond', 'A bond is a form of borrowing in which an issuer promises payments under stated terms. Bond investors face risks including issuer default, interest-rate changes and difficulty selling before maturity.'),
    'mutual fund': ('mutual fund', 'A mutual fund pools money from investors and invests it according to a stated strategy. Diversification depends on what the fund actually holds. Fees and investment losses can reduce the value of your units.'),
    'sip': ('systematic investment plan', 'A systematic investment plan is an arrangement for investing a fixed amount regularly, commonly into a mutual fund. It is an investing method, not a separate asset or a guarantee of profit.'),
}
_CONCEPT_ALIASES = {
    'portfolios':'portfolio','stocks':'stock','shares':'stock','share':'stock','investment risk':'risk','investment risks':'risk',
    'returns':'return','investment return':'return','investment returns':'return','dividends':'dividend',
    'market capitalization':'market cap','market capitalisation':'market cap','p/e':'pe ratio','p/e ratio':'pe ratio','price to earnings ratio':'pe ratio','price-to-earnings ratio':'pe ratio',
    'earnings per share':'eps','sales':'revenue','net profit':'profit','margin':'profit margin','cashflow':'cash flow',
    'compound interest':'compounding','compound annual growth rate':'cagr','allocation':'asset allocation',
    'initial public offering':'ipo','bonds':'bond','mutual funds':'mutual fund','systematic investment plan':'sip',
}


def investment_method_answer(query: str) -> str | None:
    """Recognize recurring/fund planning before the company-symbol binder.

    Stock historical projections assume an initial holding, not recurring cash
    flows. Explain the supported boundary without inventing fund data or using
    a previously selected stock as a substitute.
    """
    text=' '.join((query or '').lower().split())
    if not re.search(r'\b(?:sips?|systematic investment plans?|mutual funds?)\b',text):return None
    if re.search(r'\b(?:revenue|earnings|ebit|financial statements?|annual report|stock price|share price)\b',text):return None
    if not (re.search(r'\b(?:invest\w*|suggest\w*|recommend\w*|start|choose|best|calculate|return\w*|monthly|per month|budget|lump\s*sum)\b',text)
            or re.fullmatch(r'(?:sips?|mutual funds?)[?! .]*',text)):return None
    intro=('SIP means Systematic Investment Plan: you invest a chosen amount regularly, commonly into a mutual fund. '
           'FinDoc currently researches individual stocks; verified mutual-fund comparisons and recurring SIP return calculations are not implemented. '
           'A one-time stock illustration must not be used as a SIP estimate. ')
    monthly=bool(re.search(r'\b(?:monthly|per month|every month|each month)\b',text))
    total=bool(re.search(r'\b(?:total|entire budget|one[ -]time|lump\s*sum)\b',text))
    period=bool(re.search(r'\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s*-?\s*(?:years?|yrs?|months?)\b',text))
    questions=[]
    if not monthly and not total:questions.append('is the amount a monthly contribution or your total budget')
    if not period:questions.append('for how many years do you want to invest')
    if questions:return intro+'To discuss the plan in simple words, '+', and '.join(questions)+'? Please include SIP, the contribution frequency and the period in your reply.'
    return intro+'You have specified a budget frequency and period. When comparing actual fund documents, check the investment objective, holdings, risk level, expense ratio and exit terms. Fund selection and a numerical SIP projection need verified fund data and a recurring-contribution calculator; neither has been run here.'


def financial_education_answer(query: str) -> str | None:
    method=investment_method_answer(query)
    if method:return method
    text=' '.join((query or '').lower().strip().split())
    matched=re.fullmatch(r"(?:what(?:'s| is| are)|define|explain|help me understand|tell me about)\s+(.+)",text)
    if not matched:return None
    subject=matched.group(1).strip(' .?!')
    subject=re.sub(r'[.?!]\s*(?:please\s+)?explain\s+(?:it\s+)?(?:simply|in simple (?:words|terms)|to a beginner)$','',subject)
    subject=re.sub(r'\s+(?:please|simply|in simple (?:words|terms)|for (?:a )?beginner|to (?:a )?beginner)$','',subject).strip(' .?!')
    subject=re.sub(r'^(?:the difference between|difference between|the meaning of|meaning of|a|an|the)\s+','',subject)
    parts=re.split(r'\s+(?:and|vs\.?|versus)\s+',subject)
    if not 1<=len(parts)<=2:return None
    keys=[_CONCEPT_ALIASES.get(part,part) for part in parts]
    if any(key not in _FINANCIAL_CONCEPTS for key in keys):return None
    return '\n\n'.join(dict.fromkeys(_FINANCIAL_CONCEPTS[key][1] for key in keys))


def is_stock_quote_request(query: str) -> bool:
    text=query or ''
    return bool(re.search(r'\b(?:(?:stock|share)\s+price|market\s+quote|quote|price)\b',text,re.I)
                and not re.search(r'\b(?:invest\w*|buy|sell|hold|evaluate|recommend\w*|portfolio|strateg\w*|forecast|projection|target|years?|months?)\b',text,re.I)
                and financial_education_answer(text) is None)
