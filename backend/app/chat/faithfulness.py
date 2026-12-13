"""Per-sentence faithfulness (MASTER RUN 4, 2.4). Code only, no model call.

- Each sentence's numbers must match the sources that sentence cites. When a number is in a different source, that
  source's label is added (attribution fix). When it is in no source or evidence row, the sentence is reported.
- After the critic's single revision (or when the revision was skipped for time), sentences whose numbers are still
  in no source are removed, with a plain note, so an invented figure never reaches the user.
- Citations returned with the answer are the sources the answer cites (retrieved-but-unused passages are not shown
  as sources), and each excerpt is the part of the passage that supports the sentences citing it.
These are general rules for every answer; nothing depends on a particular question.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from app.chat import critic

_LABEL_TOKEN = re.compile(r"\b([SWMPFCR]\d+)\b")
_BRACKET = re.compile(r"\[([^\]\n]{1,200})\]")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z₹(\"'])")
_WORD = re.compile(r"[a-z]{4,}|\d[\d,]*(?:\.\d+)?")
REMOVED_NOTE = "A figure I could not find in the sources was left out."


def labels(text: str) -> list[str]:
    return list(dict.fromkeys(tok for group in _BRACKET.findall(text or "") for tok in _LABEL_TOKEN.findall(group)))


def claims(answer: str) -> list[str]:
    """Sentences of the answer, skipping headings, table rows and blank lines."""
    out = []
    for line in (answer or "").split("\n"):
        s = line.strip()
        if not s or s.startswith(("#", "|")) or set(s) <= set("-*_ "):
            continue
        out.extend(p.strip() for p in _SENT.split(s) if p.strip())
    return out


def _values(text: str) -> list[float]:
    vals = []
    for raw in critic._NUM.findall(text or ""):
        try:
            vals.append(float(raw.replace(",", "")))
        except ValueError:
            pass
    return vals


def _source_values(sources: Iterable[dict]) -> dict[str, list[float]]:
    return {s["citation_id"]: _values(f"{s.get('title') or ''} {s.get('excerpt') or ''}") for s in sources if s.get("citation_id")}


def sentence_report(question: str, answer: str, result: Any) -> list[dict[str, Any]]:
    """Per sentence with a checkable number: its labels, numbers, and where each number was found."""
    sources = list(getattr(result, "sources", []) or [])
    by_label = _source_values(sources)
    corpus = critic._corpus(question, result)
    evidence = critic._evidence_values(result)
    report = []
    for sent in claims(answer):
        nums = critic.numbers(sent)
        if not nums:
            continue
        cited = labels(sent)
        rows = []
        for raw, value, decimals in nums:
            tol = 0.5 * 10 ** -decimals
            in_cited = any(critic._grounded(value, decimals, by_label.get(l, [])) for l in cited)
            elsewhere = [l for l, vals in by_label.items() if l not in cited and critic._grounded(value, decimals, vals)]
            anywhere = in_cited or bool(elsewhere) or critic._grounded(value, decimals, corpus, evidence)
            rows.append({"number": raw, "in_cited": in_cited, "other_sources": elsewhere[:2], "grounded": anywhere,
                         "tolerance": tol})
        report.append({"sentence": sent, "labels": cited, "numbers": rows})
    return report


def fix_attribution(question: str, answer: str, result: Any) -> str:
    """Add the label of the source that actually holds a sentence's number when the sentence cites another source."""
    text = answer or ""
    for item in sentence_report(question, text, result):
        if not item["labels"]:
            continue                                         # uncited figures are handled by critic.cite_uncited_figures
        add = [l for row in item["numbers"] if not row["in_cited"] for l in row["other_sources"][:1]]
        add = [l for l in dict.fromkeys(add) if l not in item["labels"]]
        if not add or text.count(item["sentence"]) != 1:
            continue
        sent = item["sentence"]
        m = list(_BRACKET.finditer(sent))
        last = m[-1]
        fixed = sent[:last.end() - 1] + ", " + ", ".join(add) + sent[last.end() - 1:]
        text = text.replace(sent, fixed, 1)
    return text


def drop_ungrounded(question: str, answer: str, result: Any) -> tuple[str, int]:
    """Remove sentences with a number found in no source or evidence row. Keeps the answer if nothing would remain."""
    bad = [i["sentence"] for i in sentence_report(question, answer, result) if any(not r["grounded"] for r in i["numbers"])]
    if not bad:
        return answer, 0
    text = answer
    for sent in bad:
        text = re.sub(r"[ \t]*" + re.escape(sent) + r"[ \t]*", " ", text, count=1)
    text = re.sub(r"\n[ \t]*[-*•]\s*\n", "\n", re.sub(r"[ \t]{2,}", " ", text)).strip()
    if len(claims(text)) == 0:
        return answer, 0
    return text + "\n\n" + REMOVED_NOTE, len(bad)


_STOP = {"this", "that", "with", "from", "have", "been", "were", "which", "their", "there", "these", "those", "about", "into",
         "under", "over", "also", "must", "should", "would", "could", "will", "shall", "than", "then", "they", "them", "your",
         "what", "when", "where", "while", "each", "only", "such", "more", "most", "less", "does", "this", "very", "same"}
_CONTENT = re.compile(r"[a-z]{4,}")
MIN_SUPPORT = 0.25          # share of a sentence's content words that must appear in one passage


def _content(text: str) -> set:
    return {w for w in _CONTENT.findall((text or "").lower()) if w not in _STOP}


# A sentence that says something is NOT in the sources cannot have a supporting span by nature. Removing it left
# answers that never said the fact was absent (v1.2, negative/edge NE-N07). Number-free absence statements are kept.
_ABSENCE = re.compile(
    r"\b(?:not\s+(?:in|present|reported|disclosed|mentioned|stated|available|provided|found|included|given|shown|quoted)|"
    r"no\s+(?:mention|information|data|figure|disclosure|record|reference|evidence|quotes?)|"
    r"(?:does|do|did)\s*(?:n't|not)\s+(?:disclose|mention|report|state|include|contain|provide|give|show|quote)|"
    r"(?:is|are|was|were)\s*(?:n't|not)\s+(?:disclosed|reported|mentioned|stated|available|provided|included|in))\b", re.I)


def states_absence(sentence: str) -> bool:
    """True for a number-free sentence that says a fact is absent from the sources (never contains a figure)."""
    return bool(_ABSENCE.search(sentence or "")) and not critic.numbers(sentence or "")


def unsupported(answer: str, sources: list[dict]) -> list[str]:
    """Sentences with no supporting span: fewer than MIN_SUPPORT of their content words appear in any one passage and
    none of their numbers appear in a passage. Short connective sentences (< 4 content words) and number-free
    statements that something is absent from the sources are not judged."""
    passages = [(_content(s.get("excerpt") or ""), s) for s in sources if (s.get("excerpt") or "").strip()]
    if not passages:
        return []
    out = []
    for sent in claims(answer):
        words = _content(_BRACKET.sub(" ", sent))
        if len(words) < 4 or states_absence(sent):
            continue
        best = max(len(words & p) / len(words) for p, _ in passages)
        nums = [v for _, v, _ in critic.numbers(sent)]
        num_hit = any(critic._grounded(v, 1, _values(s.get("excerpt") or "")) for v in nums for _, s in passages) if nums else False
        if best < MIN_SUPPORT and not num_hit:
            out.append(sent)
    return out


def question_derived(question: str) -> list[dict]:
    """Growth rates computed from the question's own numbers (start, end, years): ((end / start) ** (1 / years) - 1) x 100.
    Traceable arithmetic on what the user typed, so the sentence check does not strip a correct CAGR (golden K03)."""
    vals = sorted({v for _, v, _ in critic.numbers(question or "")} | {float(x) for x in re.findall(r"\b(\d{1,2})\b", question or "")})
    out = []
    for a in vals:
        for b in vals:
            if 0 < a < b:
                for n in vals:
                    if 1 <= n <= 50 and n == int(n):
                        out.append({"display_value": f"{((b / a) ** (1 / n) - 1) * 100:.2f}"})
    return out[:200]


_EMPTY_ITEM = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s*$")


def _heading_like(line: str) -> bool:
    s = line.strip().strip('*#').strip()
    if re.search(r"[0-9|\[]", s) and not re.fullmatch(r"\d\s*[–-]\s*\d\s+[A-Za-z ]+", s):
        return False                        # data, tables and cited lines are content, never headings
    return bool(s) and len(s.split()) <= 8 and not re.search(r"[.!?:;\]]$", s) and not re.match(r"^(?:[-*•]|\d{1,2}[.)])\s", line.strip())


def tidy(text: str) -> str:
    """Remove list markers left empty and headings with nothing under them (after sentence filtering)."""
    lines = [ln for ln in (text or '').split('\n') if not _EMPTY_ITEM.match(ln)]
    out = []
    for i, ln in enumerate(lines):
        if _heading_like(ln):
            nxt = next((l for l in lines[i + 1:] if l.strip()), None)
            if nxt is None or _heading_like(nxt):
                continue
        out.append(ln)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def enforce(question: str, answer: str, sources: list[dict], evidence: list[dict] | None = None) -> tuple[str, dict]:
    """2b, every answer path: drop sentences with a number found in no passage or SQL result, and sentences with no
    supporting span; one plain note when anything was left out; never empties the answer."""
    from types import SimpleNamespace
    result = SimpleNamespace(sources=sources, evidence=evidence or [], notes=[])
    kept, n_num = drop_ungrounded(question, answer, result)
    body = kept[: -len(REMOVED_NOTE)].rstrip() if n_num else kept
    weak = unsupported(body, sources)
    text = body
    for sent in weak:
        text = re.sub(r"[ \t]*" + re.escape(sent) + r"[ \t]*", " ", text, count=1)
    text = re.sub(r"\n[ \t]*[-*•]\s*\n", "\n", re.sub(r"[ \t]{2,}", " ", text)).strip()
    if weak and not claims(text):
        text, weak = body, []
    text = tidy(text) or text
    if n_num or weak:
        text += "\n\n" + (REMOVED_NOTE if n_num else "A statement I could not support from the sources was left out.")
    return text, {"dropped_number_sentences": n_num, "dropped_unsupported_sentences": len(weak)}


def cited_sources(answer: str, sources: list[dict]) -> list[dict]:
    """The sources the answer cites, in the answer's order; all sources when the answer cites none."""
    used = labels(answer)
    by_id = {s.get("citation_id"): s for s in sources}
    picked = [by_id[l] for l in used if l in by_id]
    return picked or list(sources)


def support_window(text: str, sentences: list[str], size: int = 1500) -> str:
    """The `size`-character part of a passage that best supports the sentences citing it (word and number overlap);
    the start of the passage when nothing overlaps."""
    text = text or ""
    if len(text) <= size:
        return text
    want = {w.replace(",", "") for s in sentences for w in _WORD.findall(s.lower())}
    if not want:
        return text[:size]
    best, best_score, step = 0, -1, 200
    for start in range(0, max(1, len(text) - size) + step, step):
        chunk = text[start:start + size].lower()
        score = sum(2 if any(c.isdigit() for c in w) else 1 for w in want if w in chunk.replace(",", ""))
        if score > best_score:
            best, best_score = start, score
    start = best
    if start:
        sp = text.find(" ", start)
        start = sp + 1 if 0 <= sp < start + 40 else start
    window = text[start:start + size]
    return ("… " if start else "") + window.strip()


def support_spans(text: str, sentences: list[str], span: int = 600, cap: int = 2400) -> str:
    """The supporting span for each sentence citing this source (2b): the best `span`-character window per sentence,
    overlapping windows merged, joined with ' … ', at most `cap` characters. The whole passage when it fits."""
    text = text or ""
    if len(text) <= cap or not sentences:
        return text if len(text) <= cap else support_window(text, sentences, size=cap)
    picks = []
    for sent in sentences:
        want = {w.replace(",", "") for w in _WORD.findall(sent.lower())}
        if not want:
            continue
        scores = []
        for start in range(0, max(1, len(text) - span) + 50, 50):
            chunk = text[start:start + span].lower().replace(",", "")
            scores.append((start, sum(2 if any(c.isdigit() for c in w) else 1 for w in want if w in chunk)))
        top = max(sc for _, sc in scores)
        tied = [st for st, sc in scores if sc == top]
        run = [tied[0]]                                  # the first run of equally good windows; take its middle
        for st in tied[1:]:
            if st - run[-1] > 50:
                break
            run.append(st)
        best = run[len(run) // 2]
        picks.append((best, min(len(text), best + span)))
    if not picks:
        return text[:cap]
    picks.sort()
    merged = [list(picks[0])]
    for a, b in picks[1:]:
        if a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out, total = [], 0
    for a, b in merged:
        piece = text[a:b].strip()
        if total + len(piece) > cap:
            piece = piece[: max(0, cap - total)]
        if piece:
            out.append(piece); total += len(piece)
        if total >= cap:
            break
    return ("… " if merged[0][0] > 0 else "") + " … ".join(out) + (" …" if merged[-1][1] < len(text) else "")


def sentences_citing(answer: str, label: str) -> list[str]:
    return [s for s in claims(answer) if label in labels(s)]
