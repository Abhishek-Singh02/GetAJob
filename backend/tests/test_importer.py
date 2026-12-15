import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.app.models import Base
from backend.app.services.importer import (
    company_name_from_domain,
    import_hr_sheet,
    normalize_company_name,
    resolve_company_name,
)
import os

# Use in-memory DB for tests
TEST_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)

# Monkeypatch SessionLocal in importer to use test session
import backend.app.services.importer
backend.app.services.importer.SessionLocal = SessionLocal

def test_importer():
    file_path = "data/imports/Companies.xlsx"
    mapping = {
        "company": "Company",
        "name": "Name",
        "email": "Email",
        "role": "Title"
    }
    
    # Import only first 10 for test speed
    import pandas as pd
    df = pd.read_excel(file_path, nrows=10)
    df.to_excel("data/imports/Companies_small.xlsx", index=False)
    
    import_hr_sheet("data/imports/Companies_small.xlsx", mapping)
    
    db = SessionLocal()
    from backend.app.models import Company, Contact
    assert db.query(Company).count() > 0
    assert db.query(Contact).count() > 0
    db.close()


def test_company_name_from_domain():
    assert company_name_from_domain("hpl.co.in") == "Hpl"
    assert company_name_from_domain("www.acme.com") == "Acme"
    assert company_name_from_domain("hr.example.com") == "Example"
    assert company_name_from_domain(None) is None
    assert company_name_from_domain("acme") is None


def test_resolve_company_name_falls_back_to_domain_for_placeholders():
    assert resolve_company_name("Acme Corp", "acme.com") == "Acme Corp"
    assert resolve_company_name("Co", "hpl.co.in") == "Hpl"
    assert resolve_company_name(None, "acme.com") == "Acme"
    assert resolve_company_name("Co", None) == "Co"
    assert normalize_company_name("Acme Corp") == "acme"
