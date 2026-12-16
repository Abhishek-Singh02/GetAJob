import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base, Job
import backend.app.services.scraper as scraper

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def setup_db(monkeypatch):
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr(scraper, "SessionLocal", TestSession)
    yield
    Base.metadata.drop_all(bind=engine)


def _fake_df(site, rows):
    return pd.DataFrame(
        [
            {
                "site": site,
                "job_url": url,
                "title": title,
                "company": company,
                "location": loc,
                "description": "desc",
            }
            for (url, title, company, loc) in rows
        ]
    )


PROFILE = dict(
    name="test",
    terms=["software engineer"],
    locations=["Pune"],
    sites=["indeed", "naukri"],
    hours_old=72,
    results_wanted=10,
    country_indeed="India",
    sleep_range=(0, 0),
)


def test_dedupe_across_runs(monkeypatch):
    rows = [
        ("u1", "Dev", "Acme", "Pune"),
        ("u2", "Dev", "Acme", "Pune"),  # same title/company/location -> dedupe hash
    ]

    def fake_scrape(site_name, **kwargs):
        return _fake_df(site_name[0], rows)

    monkeypatch.setattr(scraper, "scrape_jobs", fake_scrape)

    scraper.scrape_and_store(**PROFILE)
    db = TestSession()
    first = db.query(Job).count()
    db.close()

    scraper.scrape_and_store(**PROFILE)
    db = TestSession()
    second = db.query(Job).count()
    db.close()

    assert first == 1
    assert second == 1


def test_one_site_failing_does_not_abort(monkeypatch):
    def fake_scrape(site_name, **kwargs):
        if site_name[0] == "indeed":
            raise RuntimeError("blocked")
        return _fake_df("naukri", [("n1", "Dev", "Foo", "Pune")])

    monkeypatch.setattr(scraper, "scrape_jobs", fake_scrape)

    stats = scraper.scrape_and_store(**PROFILE)

    assert "indeed" in stats["errors"]
    assert stats["sites"].get("naukri") == 1
    assert stats["inserted"] == 1
