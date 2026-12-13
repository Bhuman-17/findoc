"""Curated listing metadata, separate from question routing and financial evidence."""
import re
# Owner-confirmed release catalog, 19 November 2026. Unknown issuers are researched, never guessed.
UNLISTED_ISSUERS=({"name":"Jio Platforms","aliases":("jio platforms","reliance jio"),
    "parent":"Reliance Industries","parent_symbol":"RELIANCE","listing":"unlisted"},)


def investment_subject(question):
    text=(question or "").strip().rstrip(".?!")
    if re.search(r"\d|\b(?:allocation|lakh|crore|years?|monthly|portfolio)\b",text,re.I):return None
    match=re.fullmatch(r"(?:(?:i (?:want|would like) to|should i|can i)\s+)?(?:invest in|buy(?: shares in| shares of)?)\s+([\w &.'-]{2,100})",text,re.I)
    return match.group(1).strip() if match else None


def unlisted_investment(question):
    subject=investment_subject(question)
    if not subject:return None
    normalized=" ".join(subject.lower().split())
    return next((row for row in UNLISTED_ISSUERS if normalized in row['aliases']),None)
