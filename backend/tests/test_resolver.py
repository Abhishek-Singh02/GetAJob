import pytest
from backend.app.services.resolver import match_company
from backend.app.db import SessionLocal
from backend.app.models import Company, Base
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

TEST_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    # Add a company
    db = SessionLocal()
    db.add(Company(name="Google", normalized_name="google"))
    db.commit()
    db.close()
    
    yield
    Base.metadata.drop_all(bind=engine)

# Monkeypatch SessionLocal in resolver to use test session
import backend.app.services.resolver
backend.app.services.resolver.SessionLocal = SessionLocal

def test_match_company():
    assert match_company("Gooogle") is not None
    assert match_company("Amazon") is None
