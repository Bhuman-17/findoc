"""Local evidence integrity checks, independent of answer formatting.

These checks are not a semantic model judge or a specialist/Critic execution.
They fail closed when a citation was revoked, moved, or cannot be traced to its
authorized SQL chunk, and compare numeric evidence to the displayed SQL rows.
"""
from decimal import Decimal, InvalidOperation
from sqlalchemy import select
from app.db.models import DocumentChunk, DocumentRecord


def verify(db, owner, citations, evidence, rows, *, citations_required):
    invalid_sources=[]
    for citation in citations:
        if citation.source_type=='SQL':
            # The user's own data rows: valid when the query returned rows to show (their numbers are
            # checked one by one below as evidence items); never a document passage.
            if not rows:invalid_sources.append(citation.citation_id)
            continue
        pair=db.execute(select(DocumentChunk,DocumentRecord).join(DocumentRecord,
            DocumentRecord.document_uid==DocumentChunk.document_uid).where(
            DocumentChunk.chunk_uid==citation.source_ref,
            DocumentRecord.owner_sub.in_((owner,'demo-public')))).first()
        valid=False
        if pair:
            chunk,document=pair
            valid=(document.document_uid==citation.document_id and
                   chunk.page_number==citation.page_number and
                   chunk.source_filename==citation.title and bool(citation.excerpt) and
                   citation.excerpt in chunk.chunk_text)
        if not valid:invalid_sources.append(citation.citation_id)
    invalid_numbers=[]
    for item in evidence:
        try:
            # E{1-based row}-{column} is the existing evidence identity contract.
            index=int(item.evidence_id.split('-',1)[0][1:])-1
            original=rows[index][item.metric]
            display=Decimal(str(item.display_value))
            source=Decimal(str(original))
            raw=Decimal(str(item.raw_value))
            valid=(index>=0 and source.is_finite() and display==source and raw.is_finite()
                   and abs(raw-source)<=max(abs(source)*Decimal('1e-12'),Decimal('1e-12')))
        except (KeyError,IndexError,ValueError,InvalidOperation,TypeError):
            valid=False
        if not valid:invalid_numbers.append(item.evidence_id)
    return {
        'numeric_verification':{'verified':not invalid_numbers,'invalid_evidence_ids':invalid_numbers,
            'checked_values':len(evidence),'method':'Decimal evidence-to-SQL-row comparison; not independent NL-to-SQL validation'},
        'citation_verification':{'verified':not invalid_sources and (bool(citations) or not citations_required),
            'required':citations_required,'checked_sources':len(citations),'invalid_citation_ids':invalid_sources,
            'method':'Fresh authorized SQL document/chunk/page/title/excerpt match; not semantic entailment'},
    }
