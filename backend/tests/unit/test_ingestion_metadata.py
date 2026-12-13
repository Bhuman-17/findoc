from app.services.ingestion_service import infer_metadata


def test_techvision_metadata_is_detected():
    meta = infer_metadata("TechVision_Annual_Report_2024.pdf")
    assert meta["company_name"] == "TechVision Corporation"
    assert meta["fiscal_year"] == 2024


def test_uploaded_document_gets_its_own_scope():
    meta = infer_metadata("Acme_Financial_Report_2025.pdf")
    assert meta["company_name"] == "Acme Financial Report 2025"
    assert meta["fiscal_year"] == 2025
