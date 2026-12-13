"""Financial method boundaries, not company facts or substitute source evidence."""
import re


def comparison_dimensions(observations):
    """Inspect stated dimensions; never convert currencies or infer missing cells."""
    conflicts={}
    for field in ('currency','period','scope','definition'):
        values=list(dict.fromkeys(o[field] for o in observations if o.get(field)))
        if len(values)>1:conflicts[field]=values
    return {'eligible':not conflicts,'conflicts':conflicts,
        'behavior':'incompatible_dimensions' if conflicts else 'compatible_dimensions'}


def explain_method(query):
    q=query.lower()
    if re.search(r'\b(?:profit|income|earnings)\b',q) and re.search(r'\b(?:cash|cfo)\b',q) and re.search(r'\b(?:prove|guarantee|alone|necessarily)\b',q):
        return 'No. Accounting profit uses accrual accounting; it does not prove positive operating cash flow. Non-cash items and working-capital movements can separate earnings from cash generation. Check the operating cash-flow statement and its reconciliation for the same company, period and scope.'
    if re.search(r'\b(?:chunk|retrieved|retrieval)\b',q) and re.search(r'\b(?:absen\w*|missing|not disclosed|prove)\b',q):
        return 'No. Absence from a retrieved chunk is not proof that a metric is not disclosed in the report. Retrieval coverage and extraction coverage are incomplete observations. Search the full authorized filing, relevant tables and notes; distinguish not retrieved, not extracted and explicitly not disclosed.'
    if re.search(r'\b(?:industrial|segment|division)\b',q) and re.search(r'\b(?:group|consolidated)\b',q) and re.search(r'\b(?:cash flow|fcf|metric|profit|revenue)\b',q):
        return 'A segment or industrial measure cannot be presented as a consolidated group measure without an explicit reconciliation. Their accounting scope differs: financing businesses, eliminations and other group activities may be excluded. Preserve each original definition and scope; use matching source disclosures before comparing the values.'
    if re.search(r'\b(?:roe|return on equity)\b',q) and re.search(r'\b(?:ebit|operating|profit) margin\b',q):
        return 'These are not directly comparable measures. ROE relates profit attributable to equity to an equity balance; EBIT margin relates operating earnings to revenue. Their denominators and financing effects differ, and different business segments add a scope mismatch. Compare matching definitions, periods and business scopes rather than ranking these percentages against each other.'
    currencies=list(dict.fromkeys(re.findall(r'\b(?:EUR|USD|INR|GBP|JPY)\b',query.upper())))
    if len(currencies)>1 and re.search(r'\bcompar\w*\b',q):
        boundary=comparison_dimensions([{'currency':v} for v in currencies])
        if not boundary['eligible']:
            return 'Currency differs across the requested accounts. Absolute amounts cannot be compared on a common monetary basis without a stated exchange-rate source, date and translation method. Keep the original currencies separate; comparable dimensionless margins may be examined only after matching definitions, periods and scope. Missing issuer statements or FX evidence remain unavailable.'
    if re.search(r'\b(?:best|suitable|recommend\w*)\b',q) and re.search(r'\b(?:for me|myself|my needs)\b',q):
        return 'What is your investment goal, time horizon and risk tolerance? Also specify liquidity needs and any existing holdings or constraints. Without those inputs I can compare evidence and explain risks, but cannot identify a best investment for your circumstances.'
    return None
