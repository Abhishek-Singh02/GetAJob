from backend.app.services import templates as tpl
from backend.app.services.default_templates import (
    APPLICATION_BODY,
    APPLICATION_SUBJECT,
    OUTREACH_BODY,
    OUTREACH_SUBJECT,
)


def test_context_contains_sender_profile_details():
    ctx = tpl.build_context(
        contact_name="Priya Sharma",
        company="Acme",
        job_title="Senior Frontend Engineer",
        job_url="https://example.com/job/1",
        matched_keywords=["React", "TypeScript"],
    )
    assert ctx["hr_first_name"] == "Priya"
    assert ctx["sender_name"]
    assert ctx["expected_ctc"]
    assert ctx["notice_period"]
    assert ctx["portfolio_url"].startswith("http")
    assert ctx["linkedin_url"].startswith("http")
    assert ctx["github_url"].startswith("http")
    assert ctx["matched_keywords"] == "React, TypeScript"


def test_application_template_renders_all_sections():
    ctx = tpl.build_context(
        contact_name="Priya Sharma",
        company="Acme",
        job_title="Senior Frontend Engineer",
        matched_keywords=["React", "TypeScript", "Next.js"],
    )
    subject = tpl.render(APPLICATION_SUBJECT, ctx)
    body = tpl.render(APPLICATION_BODY, ctx)

    assert "Senior Frontend Engineer" in subject
    assert "Acme" in subject

    assert "Hi Priya," in body
    assert "Acme" in body
    assert "Senior Frontend Engineer" in body
    assert ctx["expected_ctc"] in body
    assert ctx["notice_period"] in body
    assert ctx["portfolio_url"] in body
    assert ctx["linkedin_url"] in body
    assert ctx["github_url"] in body
    assert ctx["sender_phone"] in body
    assert "- " in body  # bullet list of highlights


def test_outreach_template_renders_all_sections():
    ctx = tpl.build_context(contact_name="Rahul", company="Globex")
    subject = tpl.render(OUTREACH_SUBJECT, ctx)
    body = tpl.render(OUTREACH_BODY, ctx)

    assert "Globex" in subject
    assert "Hi Rahul," in body
    assert "Globex" in body
    assert ctx["expected_ctc"] in body
    assert ctx["notice_period"] in body
    assert ctx["portfolio_url"] in body
    assert ctx["linkedin_url"] in body


def test_templates_expose_new_variables():
    for var in (
        "sender_title",
        "sender_phone",
        "sender_email",
        "sender_location",
        "sender_years",
        "expected_ctc",
        "notice_period",
        "roles",
        "stack",
        "highlights",
        "linkedin_url",
    ):
        assert var in tpl.TEMPLATE_VARIABLES


def test_default_templates_reference_only_known_variables():
    known = set(tpl.TEMPLATE_VARIABLES)
    for body in (APPLICATION_BODY, OUTREACH_BODY):
        used = set(tpl.extract_variables(body))
        assert used <= known, f"unknown variables: {used - known}"
