"""Professional default email templates for applications and outreach."""

from __future__ import annotations

APPLICATION_SUBJECT = (
    "{{ job_title }} at {{ company }} - {{ sender_name }} (React / Next.js / Node.js)"
)

APPLICATION_BODY = """Hi {{ hr_first_name }},

I'm {{ sender_name }}, a {{ sender_title }} with {{ sender_years }}+ years of experience building production web products end to end.

I came across the {{ job_title }} opening at {{ company }} and believe it's a strong match for what I do. My work sits squarely in {{ matched_keywords or 'React, Next.js, TypeScript and Node.js' }} - the same stack your team uses - and I've shipped both sides of that stack in production, not just prototyped it.

A few things I've delivered that map to what this role likely needs:

{{ highlights }}

Why {{ company }} specifically: I'm looking to join {{ target_companies }}, and {{ company }} is exactly the kind of team where that work matters. I read the role as needing someone who can own features end to end, from schema to screen, and that's the mode I've worked in throughout my career.

A few practical details up front, so we can skip the back-and-forth:

- Location: {{ sender_location }} - {{ sender_remote }}
- Compensation expectation: {{ expected_ctc }} INR
- Notice period: {{ notice_period }}
- Stack: {{ stack }}

I've attached my resume and cover letter for {{ company }}. If it looks like a fit, I'd welcome a short conversation about the team's priorities for this role and what you'd need from me in the first 90 days. If the timing or the scope isn't right, a quick note either way is genuinely appreciated.

Portfolio: {{ portfolio_url }}
LinkedIn: {{ linkedin_url }}
GitHub: {{ github_url }}
Phone: {{ sender_phone }}

Thank you for your time, {{ hr_first_name }}. Looking forward to hearing from you.

Best regards,
{{ sender_name }}
{{ sender_title }}
{{ sender_location }} | {{ sender_phone }} | {{ sender_email }}
{{ linkedin_url }}
"""

OUTREACH_SUBJECT = (
    "{{ sender_name }} - Senior Software Engineer (React / Node.js) - {{ company }}"
)

OUTREACH_BODY = """Hi {{ hr_first_name }},

I'm {{ sender_name }}, a {{ sender_title }} based in {{ sender_location }}, and I'm reaching out because I think {{ company }} might be hiring for {{ roles }}.

I'm a {{ sender_years }}+ year engineer who works across the whole stack - {{ stack }} - and I've led work end to end:

{{ highlights }}

The kind of work I'm looking for sits with {{ target_companies }}, which is why I'm writing to you directly rather than applying through a portal.

For context, so this is easy to assess:

- Location: {{ sender_location }} - {{ sender_remote }}
- Compensation expectation: {{ expected_ctc }} INR
- Notice period: {{ notice_period }}
- Role families of interest: {{ roles }}

My resume is attached. If there's an open role for a frontend, fullstack or senior software engineer, or a team you think would benefit from a conversation, I'd be glad to share more detail on how I've handled similar work.

Portfolio: {{ portfolio_url }}
LinkedIn: {{ linkedin_url }}
GitHub: {{ github_url }}
Phone: {{ sender_phone }}

Happy to hear how things are going at {{ company }}. And if this isn't relevant, a quick "not right now" is all I need - I won't follow up.

Best regards,
{{ sender_name }}
{{ sender_title }}
{{ sender_location }} | {{ sender_phone }} | {{ sender_email }}
{{ linkedin_url }}
"""

FOLLOWUP_SUBJECT = "Following up - {{ job_title }} at {{ company }}"

FOLLOWUP_BODY = """Hi {{ hr_first_name }},

Following up on my note about the {{ job_title }} role at {{ company }}.

I'm {{ sender_name }}, a {{ sender_title }} with {{ sender_years }}+ years of experience across {{ stack }}. I included a few relevant deliverables in my original email, but I know inboxes are busy, so here is the short version:

{{ highlights }}

- Location: {{ sender_location }} - {{ sender_remote }}
- Compensation expectation: {{ expected_ctc }} INR
- Notice period: {{ notice_period }}

Portfolio: {{ portfolio_url }}
LinkedIn: {{ linkedin_url }}

If the role is open or planned, I'm happy to share more detail, take a screening call, or complete a follow-up exercise. If it isn't a fit, no follow-up from me.

Best regards,
{{ sender_name }}
{{ sender_title }}
{{ sender_phone }}
"""

DEFAULT_TEMPLATES = [
    {
        "name": "Application - Frontend",
        "kind": "application",
        "role_family": "frontend",
        "subject": APPLICATION_SUBJECT,
        "body_text": APPLICATION_BODY,
    },
    {
        "name": "Application - Fullstack",
        "kind": "application",
        "role_family": "fullstack",
        "subject": APPLICATION_SUBJECT,
        "body_text": APPLICATION_BODY,
    },
    {
        "name": "Application - Backend",
        "kind": "application",
        "role_family": "backend",
        "subject": APPLICATION_SUBJECT,
        "body_text": APPLICATION_BODY,
    },
    {
        "name": "Application - General",
        "kind": "application",
        "role_family": None,
        "subject": APPLICATION_SUBJECT,
        "body_text": APPLICATION_BODY,
    },
    {
        "name": "Outreach - General",
        "kind": "outreach",
        "role_family": None,
        "subject": OUTREACH_SUBJECT,
        "body_text": OUTREACH_BODY,
    },
    {
        "name": "Follow-up - General",
        "kind": "followup",
        "role_family": None,
        "subject": FOLLOWUP_SUBJECT,
        "body_text": FOLLOWUP_BODY,
    },
]
