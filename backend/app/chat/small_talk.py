"""Whole-message small talk route: no model, retrieval, source scope or new agent."""
import re
import unicodedata
PROMPTS=("What is SIP?", "How did the markets do today?", "Compare TCS and Infosys")
_UNIT=(r"(?:h+i+|h+e+l+o+|h+e+y+|hiya+|yo+|sup+|w[ha]+ss?u+p+|namaste+|namaskar|"
       r"good\s*(?:morning|afternoon|evening|night)|how\s+(?:are|r)\s+(?:you|u)(?:\s+doing)?(?:\s+today)?|"
       r"how s it going|what s up|what is up|who are you|what can you do|"
       r"thanks*|thank you(?: so much)?|thx|ty|ok(?:ay)?|cool|great|nice|awesome|got it|"
       r"bye+|good\s*bye|see you|help|kaise ho|kaisa hai|kya haal hai|shukriya|dhanyavaad)"
       r"(?:\s+(?:there|fin|findoc|buddy|bro|dude|again|so much|a lot))*")
_PURE=re.compile(r"^(?:"+_UNIT+r")(?:\s+(?:"+_UNIT+r"))*$",re.I)


def kind(message):
    text=unicodedata.normalize("NFKC",message or "").strip().lower()
    if not text or len(text)>220:return None
    normalized=" ".join("".join(" " if unicodedata.category(ch)[0] in "PS" else ch for ch in text).split())
    if not normalized:
        return "greeting" if any(ord(c)>=0x1f300 or c in "\u263a\u270b\u2764" for c in text) else None
    if not _PURE.fullmatch(normalized):return None
    if re.search(r"\b(?:kaise|kaisa|haal|namaste|namaskar|shukriya|dhanyavaad)\b",normalized):return "hinglish"
    if re.search(r"\b(?:thank|thanks|thx|ty)\b",normalized):return "thanks"
    if re.search(r"\b(?:bye|goodbye|see you)\b",normalized):return "bye"
    return "greeting"


def reply(message,first_name=None,*,forced=False):
    intent=kind(message)
    if intent is None and not forced:return None
    name=(first_name or "").split()[0] if first_name else ""
    name=name if name.isalpha() and len(name)<=30 else ""
    address=(", "+name) if name else ""
    if intent=="hinglish":
        answer="Namaste"+address+"! Kaise madad karun?\nMain finance samjha sakta hoon, markets aur companies dekh sakta hoon, aur aapke reports padh sakta hoon."
    else:
        first={"thanks":"You're welcome", "bye":"See you soon"}.get(intent,"Hello")
        answer=first+address+"!\nI can explain finance, check markets, compare companies and help with your reports."
    return {"answer":answer,"followups":list(PROMPTS),"intent":intent or "greeting"}
