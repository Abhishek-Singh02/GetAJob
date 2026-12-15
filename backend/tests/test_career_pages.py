from backend.app.services.career_pages import extract_emails, find_emails_for_domain


def test_extract_emails_filters_noreply_and_dedupes():
    html = """
    <p>Contact hr@acme.com or careers@acme.com</p>
    <p>Do not reply to noreply@acme.com</p>
    <a href="mailto:HR@ACME.COM">mail</a>
    """
    emails = extract_emails(html)
    assert "hr@acme.com" in emails
    assert "careers@acme.com" in emails
    assert "noreply@acme.com" not in emails
    assert len(emails) == len(set(emails))


def test_find_emails_for_domain(monkeypatch):
    import backend.app.services.career_pages as cp

    class FakeResp:
        status_code = 200
        headers = {"content-type": "text/html"}
        text = "<a href='mailto:talent@example.org'>talent@example.org</a>"

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            return FakeResp()

    monkeypatch.setattr(cp.httpx, "Client", FakeClient)
    emails = find_emails_for_domain("example.org")
    assert emails == ["talent@example.org"]
