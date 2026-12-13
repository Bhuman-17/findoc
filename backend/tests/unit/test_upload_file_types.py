"""Upload formats, exact arithmetic/provenance and one-call vision; all providers mocked."""
import json
from types import SimpleNamespace as NS

import pytest
from app.services import ingestion_service as ing
from app.services import table_rows as tr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def workbook(tmp_path):
    from openpyxl import Workbook
    book=Workbook();book.active.title='North'
    for sheet in [book.active,book.create_sheet('South')]:
        sheet.append(['Business','Revenue (INR)']);sheet.append(['Alpha',120]);sheet.append(['Beta',80]);sheet.append(['Total',200])
    path=tmp_path/'regional.xlsx';book.save(path)
    return path


def spreadsheet_rows(path):
    chunks,meta=ing.build_chunks(path,owner_sub='fixture-a')
    return chunks,meta,tr.rows_for(meta['document_uid'],'fixture-a',tr.extract_tables(meta['_table_pages']))


def test_two_sheets_keep_identical_tables_separate_and_retain_physical_locations(workbook):
    chunks,meta,rows=spreadsheet_rows(workbook)
    assert len(rows)==6 and len({r['table_id'] for r in rows})==2
    assert {c['metadata_json']['sheet_name'] for c in chunks}=={'North','South'}
    assert all(c['metadata_json']['row_start']==2 and c['metadata_json']['row_end']==4 for c in chunks)
    total=tr.answer('What is the sum of Revenue in North sheet?',rows)
    assert '200' in total['headline'] and len(total['source_locations'])==1
    assert total['source_locations'][0]['sheet_name']=='North'
    together=tr.answer('Sum Revenue across all sheets',rows)
    assert '400' in together['headline'] and len(together['source_locations'])==2
    assert len(together['rows'])==4 # No double-counting the printed Total rows.
    compared=tr.answer('Compare Revenue between North and South sheets',rows)
    assert {r['label']:r['value'] for r in compared['rows']}=={'North':200,'South':200}


def test_large_sheet_blocks_are_merged_before_sum_and_csv_strings_keep_leading_zero(tmp_path):
    path=tmp_path/'values.csv';path.write_text('Business,Revenue (INR)\n'+''.join(f'{i:04d},1\n' for i in range(161)),encoding='utf-8')
    chunks,meta,rows=spreadsheet_rows(path)
    assert len(rows)==161 and rows[0]['label']=='0000'
    assert len({r['table_id'] for r in rows})==3
    result=tr.answer('Sum Revenue in CSV sheet',rows)
    assert '161' in result['headline'] and result['source_locations'][0]['row_end']==162
    assert any(c['metadata_json']['row_start']==162 for c in chunks)


def test_unknown_financial_metric_is_never_substituted_with_first_column(workbook):
    _,_,rows=spreadsheet_rows(workbook)
    assert tr.answer('Sum EBITDA in North sheet',rows) is None
    assert tr.answer('Compare debt between North and South sheets',rows) is None
    assert tr.answer('Sum WidgetCount in North sheet',rows) is None
    assert tr.answer('Rank the rows by WidgetCount in North sheet',rows) is None


@pytest.fixture
def stored_files(monkeypatch,tmp_path):
    from app.db import init_db, session
    from app.db.models import DocumentRecord, DocumentTableRow
    engine=create_engine('sqlite:///'+str(tmp_path/'files.db'))
    DocumentRecord.__table__.create(engine);DocumentTableRow.__table__.create(engine)
    local=sessionmaker(bind=engine)
    monkeypatch.setattr(session,'SessionLocal',local);monkeypatch.setattr(init_db,'table_available',lambda name:True)
    yield local
    engine.dispose()


def test_exact_chat_citations_include_filename_sheet_row_and_owner_isolation(workbook,stored_files):
    from app.chat.exact_table_lane import build
    from app.db.models import DocumentRecord, DocumentTableRow
    _,meta,rows=spreadsheet_rows(workbook);uid=meta['document_uid']
    with stored_files() as db:
        db.add(DocumentRecord(document_uid=uid,owner_sub='fixture-a',filename='regional.xlsx',stored_path='fixture-only',file_type='xlsx'))
        db.add_all(DocumentTableRow(**r) for r in rows);db.commit()
    answer=build('Sum Revenue across all sheets',uid,'fixture-a')
    assert '400' in answer['answer'] and answer['cards'][0]['marker'].startswith('EXACT')
    assert {c['sheet_name'] for c in answer['citations']}=={'North','South'}
    assert all(c['title']=='regional.xlsx' and c['row_start']==2 and c['row_end']==4 for c in answer['citations'])
    assert build('Sum Revenue',uid,'fixture-b') is None
    missing=build('Sum EBITDA in North sheet',uid,'fixture-a')
    assert 'not found in this document' in missing['answer'] and not missing['citations']


def test_exact_total_refuses_partial_row_limit_instead_of_silently_summing_prefix(stored_files):
    from app.chat.exact_table_lane import build
    from app.db.models import DocumentRecord, DocumentTableRow
    pages=[{'page_number':1,'text':'## Revenue\n|Item|Revenue|\n|---|---|\n'+''.join(f'|R{i}|1|\n' for i in range(tr.ROW_LIMIT+1))}]
    with stored_files() as db:
        db.add(DocumentRecord(document_uid='large',owner_sub='fixture-a',filename='large.pdf',stored_path='fixture',file_type='pdf'))
        db.add_all(DocumentTableRow(**r) for r in tr.rows_for('large','fixture-a',tr.extract_tables(pages)));db.commit()
    result=build('Sum Revenue','large','fixture-a')
    assert 'cannot give a complete total' in result['answer'] and not result['cards']


def image_extraction():
    return {'title':'Revenue by business','tables':[{'title':'Revenue (INR)','headers':['Business','Revenue (INR)'],'rows':[['Alpha',120],['Beta',80]]}],
            'kpis':[{'label':'Total Revenue','value':200,'currency':'INR','period':'FY2026'}],'unreadable':['Small footer']}


@pytest.mark.parametrize('failure',[False,True])
def test_actual_vision_method_has_one_request_and_no_independent_validation_or_retry(monkeypatch,failure):
    from collections import Counter

    from app.services import provider_health
    from app.services.llm_service import LLMService
    monkeypatch.setattr(provider_health,'_COUNTS',Counter());monkeypatch.setattr(provider_health,'_LAST',None)
    service=LLMService();calls=[]
    usage=[];monkeypatch.setattr(service,'_record_usage',lambda response,operation:usage.append(operation))
    def create(**kw):
        calls.append(kw)
        if failure:raise TimeoutError('fixture provider timeout')
        return NS(choices=[NS(message=NS(content=json.dumps(image_extraction())))],usage=None)
    monkeypatch.setattr(service,'_ensure',lambda:NS(chat=NS(completions=NS(create=create))))
    result=service.analyze_financial_image(b'fixture-pixels')
    assert len(calls)==1
    if failure:assert result is None and usage==[]
    else:
        assert usage==['image_structured_extraction']
        assert result['extraction']['tables'] and result['validation']['verified'] is False
        assert result['validation']['missing_items']==['Small footer']


@pytest.mark.parametrize('extension',['png','jpg','jpeg','webp'])
@pytest.mark.parametrize('vision_ok',[True,False])
def test_native_image_ingestion_never_uses_paid_caption_fallback_and_marks_image_location(tmp_path,monkeypatch,extension,vision_ok):
    from app.services.llm_service import llm_service
    path=tmp_path/('chart.'+extension);path.write_bytes(b'fixture-pixels')
    monkeypatch.setattr(ing,'_extract_with_llamaparse',lambda p:([{'page_number':1,'text':'Visible Revenue table','content_type':'ocr'}],1))
    calls=[]
    def vision(*a,**kw):calls.append(1);return {'extraction':image_extraction(),'validation':{'verified':False}} if vision_ok else None
    monkeypatch.setattr(llm_service,'analyze_financial_image',vision)
    monkeypatch.setattr(llm_service,'caption_image',lambda *a,**kw:pytest.fail('No paid image fallback'))
    chunks,meta=ing.build_chunks(path,owner_sub='fixture-a')
    assert calls==[1] and all(c['metadata_json']['source_kind']=='image' for c in chunks)
    assert meta['parse_report']['vision_generation_budget']==1 and meta['parse_report']['independent_pixel_validation'] is False
    assert '_visual_seed' in meta
    if vision_ok:
        rows=tr.rows_for(meta['document_uid'],'fixture-a',tr.extract_tables(meta['_table_pages']))
        assert '200' in tr.answer('Sum Revenue',rows)['headline']
    else:
        assert not meta['parse_report']['vision_result_returned'] and 'unavailable' in meta['parse_report']['parser']
        assert any('Vision extraction was unavailable' in w for w in meta['extraction_warnings'])


def test_vision_result_survives_primary_image_ocr_failure_with_no_second_generation(tmp_path,monkeypatch):
    from app.services.llm_service import llm_service
    path=tmp_path/'image.png';path.write_bytes(b'fixture')
    def primary(*a):raise RuntimeError('fixture OCR unavailable')
    monkeypatch.setattr(ing,'_extract_with_llamaparse',primary)
    monkeypatch.setattr(llm_service,'analyze_financial_image',lambda *a,**kw:{'extraction':image_extraction(),'validation':{'verified':False}})
    _,meta=ing.build_chunks(path,owner_sub='fixture-a')
    assert not meta['parse_report']['llamaparse_used'] and meta['parse_report']['fallback']


def test_structured_normalizer_reuses_vision_payload_without_model_calls(tmp_path,monkeypatch):
    from app.db.base import Base
    from app.db.models import DocumentChunk, DocumentRecord
    from app.services import structured_extraction_service as se
    from app.services.source_locations import visual_payload
    engine=create_engine('sqlite:///'+str(tmp_path/'normalizer.db'));Base.metadata.create_all(engine)
    local=sessionmaker(bind=engine);monkeypatch.setattr(se,'SessionLocal',local)
    with local() as db:
        db.add(DocumentRecord(document_uid='image',owner_sub='fixture-a',filename='image.png',stored_path='fixture',file_type='png'))
        db.add(DocumentChunk(document_uid='image',chunk_uid='image-1',chunk_text='Revenue 200 INR FY2026',company_name='Fixture',fiscal_year=2026,page_number=1,source_filename='image.png',content_type='image',metadata_json={}))
        db.commit()
    monkeypatch.setattr(se.structured_extractor,'_extract_batch',lambda *a:pytest.fail('No second model extraction for an image'))
    result=se.structured_extractor.extract('image',extracted_payload=visual_payload(image_extraction()))
    assert result['metrics']>=1
    engine.dispose()


def test_text_pdf_table_and_scanned_page_keep_file_page_and_table_provenance(tmp_path,monkeypatch):
    import pymupdf
    from app.core.settings import settings
    pdf=pymupdf.open();page=pdf.new_page();page.insert_text((72,72),'Revenue table\nBusiness Revenue\nAlpha 120\nBeta 80')
    import io

    from PIL import Image, ImageDraw
    image=Image.new('RGB',(800,1000),'white');ImageDraw.Draw(image).text((50,50),'Policy review happens annually.',fill='black')
    raw=io.BytesIO();image.save(raw,format='PNG')
    page=pdf.new_page();page.insert_image(page.rect,stream=raw.getvalue())
    path=tmp_path/'report.pdf';pdf.save(path);pdf.close()
    monkeypatch.setattr(settings,'read_chart_images',False)
    monkeypatch.setattr(ing,'_extract_with_llamaparse',lambda p:([{'page_number':1,'text':'## Revenue\n|Business|Revenue|\n|---|---|\n|Alpha|120|\n|Beta|80|'}],1))
    pages,count=ing._extract_pdf(path,reader=lambda pixels,purpose:'Scanned text: policy review happens annually.')
    assert count==2 and {p['page_number'] for p in pages}=={1,2}
    monkeypatch.setattr(ing,'_extract_pdf',lambda p:(pages,count))
    chunks,meta=ing.build_chunks(path,owner_sub='fixture-a')
    assert all(c['source_filename']=='report.pdf' for c in chunks)
    assert any(c['metadata_json'].get('table_id') for c in chunks if c['page_number']==1)
    assert any(c['page_number']==2 and 'annually' in c['chunk_text'] for c in chunks)


def test_rag_citations_copy_location_metadata_instead_of_model_generated_locations(monkeypatch):
    from app.schemas.api import Citation
    from app.services.rag_service import RAGService
    service=RAGService()
    chunk=NS(source_filename='source.xlsx',page_number=None,text='Revenue 200',chunk_uid='c1',document_id='d1',metadata={'source_kind':'spreadsheet','sheet_name':'North','row_start':2,'row_end':3})
    monkeypatch.setattr(service,'retrieve',lambda *a,**kw:[chunk])
    result=service.evidence('Revenue')
    citation=Citation(**result['citations'][0])
    assert citation.sheet_name=='North' and citation.row_start==2 and citation.row_end==3
    assert 'sheet "North", rows 2-3' in result['context_parts'][0]


def test_unanswerable_document_question_is_not_fabricated_when_no_evidence_exists(monkeypatch):
    from app.services.rag_service import RAGService
    service=RAGService();monkeypatch.setattr(service,'retrieve',lambda *a,**kw:[])
    result=service.answer('What is the undisclosed debt?',document_id='fixture')
    assert result['answer']=="This report doesn't mention that." and not result['citations']


def test_total_only_spreadsheet_is_not_discarded_or_crashed(tmp_path):
    path=tmp_path/'totals.csv';path.write_text('Business,Revenue (INR)\nTotal,200\n',encoding='utf-8')
    _,_,rows=spreadsheet_rows(path)
    assert '200' in tr.answer('Sum Revenue',rows)['headline']


@pytest.mark.parametrize('header',['Profit (INR)','Revenue (USD)'])
def test_workbook_total_never_ignores_a_missing_metric_or_mixes_currency(workbook,header):
    from openpyxl import load_workbook
    book=load_workbook(workbook);book['South']['B1']=header;book.save(workbook)
    _,_,rows=spreadsheet_rows(workbook)
    assert tr.answer('Sum Revenue across all sheets',rows) is None


def test_percentage_column_does_not_inherit_currency_unit_from_other_column():
    pages=[{'page_number':1,'text':'## Revenue (INR)\n|Business|Revenue|Margin (%)|\n|---|---|---|\n|Alpha|120|20|\n|Beta|80|10|'}]
    rows=tr.rows_for('d','o',tr.extract_tables(pages))
    result=tr.answer('Rank Business by Margin',rows)
    assert result['unit']=='%' and result['rows'][0]['value']==20


@pytest.mark.parametrize('status',[401,429,503,None])
def test_document_compose_provider_failure_never_becomes_an_evidence_fallback(monkeypatch,status):
    from collections import Counter

    from app.services import provider_health
    from app.services.llm_service import llm_service
    from app.services.rag_service import RAGService
    monkeypatch.setattr(provider_health,'_COUNTS',Counter());monkeypatch.setattr(provider_health,'_LAST',None)
    service=RAGService()
    chunk=NS(source_filename='report.pdf',page_number=1,text='Fixture evidence',chunk_uid='c1',document_id='d1',metadata={})
    monkeypatch.setattr(service,'retrieve',lambda *a,**kw:[chunk])
    def fail(*a,**kw):
        if status is None:raise TimeoutError('fixture timeout')
        error=RuntimeError('fixture private provider body');error.status_code=status;raise error
    monkeypatch.setattr(llm_service,'complete',fail)
    with pytest.raises(provider_health.ProviderUnavailable):service.answer('Revenue?',document_id='d1')
    assert provider_health.metrics()['total']==1
