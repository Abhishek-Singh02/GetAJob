import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.app.models import Base
from backend.app.services.importer import import_hr_sheet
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
