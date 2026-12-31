import re
from typing import Any
from urllib.parse import quote

from jinja2.sandbox import SandboxedEnvironment


EMAIL_CATEGORIES: dict[str, str] = {
    "job_application": "Job application",
    "follow_up": "Follow-up email",
    "sales_outreach": "Sales outreach",
    "customer_support": "Customer support",
    "meeting_request": "Meeting request",
    "business_proposal": "Business proposal",
    "internship_application": "Internship application",
    "thank_you": "Thank-you email",
}

EMAIL_TONES: tuple[str, ...] = ("professional", "formal", "friendly", "concise")

_ENV = SandboxedEnvironment(
    autoescape=False,
    trim_blocks=False,
    lstrip_blocks=False,
)

# ---------------------------------------------------------------------------
# Jinja2 Template Registry (2 distinct templates per supported category)
# ---------------------------------------------------------------------------

_EMAIL_TEMPLATES: dict[str, list[dict[str, str]]] = {
    "job_application": [
        {
            "id": "job_application.direct_fit",
            "name": "Direct Role Fit",
            "description": "Clear application highlighting role alignment, experience, and skills.",
            "subject": (
                "{% if role_title and recipient_company %}Application for {{ role_title }} at {{ recipient_company }}"
                "{% elif role_title %}Application for {{ role_title }}"
                "{% elif recipient_company %}Job Application — {{ recipient_company }}"
                "{% else %}Job Application{% endif %}"
                "{% if sender_name %} | {{ sender_name }}{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if tone == 'concise' %}"
                "I am applying for {% if role_title %}the {{ role_title }} role{% else %}an open position{% endif %}"
                "{% if recipient_company %} at {{ recipient_company }}{% endif %}."
                "{% if experience_summary %} I bring {{ experience_summary }}.{% endif %}"
                "{% if skills_text %} Key skills: {{ skills_text }}.{% endif %}"
                "{% if project_or_topic %} Highlight: {{ project_or_topic }}.{% endif %}\n\n"
                "{% if portfolio_or_link %}Portfolio/Profile: {{ portfolio_or_link }}\n\n{% endif %}"
                "I would welcome the opportunity to discuss how I can contribute.\n\n"
                "{% else %}"
                "{% if tone == 'formal' %}"
                "I am writing to formally submit my application for {% if role_title %}the position of {{ role_title }}{% else %}the advertised role{% endif %}"
                "{% if recipient_company %} with {{ recipient_company }}{% endif %}."
                "{% elif tone == 'friendly' %}"
                "I'm excited to apply for {% if role_title %}the {{ role_title }} role{% else %}the open opportunity{% endif %}"
                "{% if recipient_company %} at {{ recipient_company }}{% endif %}!"
                "{% else %}"
                "I am writing to express my strong interest in {% if role_title %}the {{ role_title }} position{% else %}the open role{% endif %}"
                "{% if recipient_company %} at {{ recipient_company }}{% endif %}."
                "{% endif %}\n\n"
                "{% if experience_summary %}"
                "With {{ experience_summary }}, I am well positioned to contribute effectively to your team. "
                "{% elif sender_role %}"
                "Currently working as a {{ sender_role }}, I am eager to bring my practical background to your team. "
                "{% endif %}"
                "{% if education_summary %}My academic background includes {{ education_summary }}. {% endif %}"
                "{% if skills_text %}My core strengths include {{ skills_text }}.{% endif %}\n\n"
                "{% if key_points %}"
                "Relevant highlights:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% elif project_or_topic %}"
                "In particular, I have focused on {{ project_or_topic }}, which closely aligns with this role.\n\n"
                "{% endif %}"
                "{% if portfolio_or_link %}You can review my work and profile here: {{ portfolio_or_link }}\n\n{% endif %}"
                "{% if timeline %}I am available to start {{ timeline }}.\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}I would appreciate the opportunity to discuss how my background aligns with your team's goals. Please let me know a convenient time to connect.{% endif %}\n\n"
                "{% endif %}"
                "{{ signature }}"
            ),
        },
        {
            "id": "job_application.impact_led",
            "name": "Achievement & Skills Led",
            "description": "Opens with skills and value delivered before inviting an interview.",
            "subject": (
                "{% if sender_name and role_title %}{{ sender_name }} — {{ role_title }} Application"
                "{% elif role_title %}Interested in {{ role_title }}{% if recipient_company %} ({{ recipient_company }}){% endif %}"
                "{% elif recipient_company %}Candidacy for {{ recipient_company }}"
                "{% else %}Application for Consideration{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if skills_text and role_title %}"
                "Combining experience in {{ skills_text }}, I would love to bring measurable impact to {% if recipient_company %}{{ recipient_company }}{% else %}your team{% endif %} as a {{ role_title }}."
                "{% elif experience_summary %}"
                "Bringing {{ experience_summary }}, I am reaching out regarding {% if role_title %}the {{ role_title }} opportunity{% else %}opportunities{% endif %}{% if recipient_company %} at {{ recipient_company }}{% endif %}."
                "{% else %}"
                "I am reaching out to apply for {% if role_title %}the {{ role_title }} opportunity{% else %}a relevant position{% endif %}{% if recipient_company %} at {{ recipient_company }}{% endif %}."
                "{% endif %}\n\n"
                "{% if tone == 'concise' %}"
                "{% if key_points %}{% for point in key_points[:2] %}- {{ point }}\n{% endfor %}\n{% endif %}"
                "{% if portfolio_or_link %}Work sample: {{ portfolio_or_link }}\n\n{% endif %}"
                "Happy to share my resume and speak briefly this week.\n\n"
                "{% else %}"
                "{% if project_or_topic %}"
                "Recently, I worked on {{ project_or_topic }}, sharpening both my execution and problem-solving skills.\n\n"
                "{% endif %}"
                "{% if key_points %}"
                "A few reasons I believe I would be a strong fit:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if education_summary %}Academic background: {{ education_summary }}.\n\n{% endif %}"
                "{% if portfolio_or_link %}More details and samples are available at {{ portfolio_or_link }}.\n\n{% endif %}"
                "{% if timeline %}Availability: {{ timeline }}.\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% elif tone == 'formal' %}I would be grateful for an opportunity to speak further regarding this role at your convenience.{% elif tone == 'friendly' %}I'd love to chat about the team and how I can help—let me know when works best for you!{% else %}Would you be open to a brief conversation to discuss the role and next steps?{% endif %}\n\n"
                "{% endif %}"
                "{{ signature }}"
            ),
        },
    ],
    "follow_up": [
        {
            "id": "follow_up.post_conversation",
            "name": "Post-Conversation Follow-Up",
            "description": "Recaps discussion points and outlines clear next steps.",
            "subject": (
                "{% if project_or_topic %}Following up: {{ project_or_topic }}"
                "{% elif recipient_company %}Following up with {{ recipient_company }}"
                "{% else %}Following up on our recent conversation{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if tone == 'concise' %}"
                "Following up on {% if project_or_topic %}{{ project_or_topic }}{% else %}our previous message{% endif %}."
                "{% if proposed_date_time %} Proposed time: {{ proposed_date_time }}.{% endif %}"
                "{% if call_to_action %} {{ call_to_action }}{% else %} Please let me know how you would like to proceed.{% endif %}\n\n"
                "{% else %}"
                "{% if tone == 'friendly' %}"
                "Hope you're having a great week! I wanted to follow up on {% if project_or_topic %}{{ project_or_topic }}{% else %}our recent conversation{% endif %}."
                "{% elif tone == 'formal' %}"
                "I am writing to follow up regarding {% if project_or_topic %}{{ project_or_topic }}{% else %}our recent correspondence{% endif %}."
                "{% else %}"
                "I hope all is well. I am following up on {% if project_or_topic %}{{ project_or_topic }}{% else %}our recent discussion{% endif %}."
                "{% endif %}\n\n"
                "{% if key_points %}"
                "Here is a quick summary of what we covered:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if proposed_date_time %}As discussed, we are targeting {{ proposed_date_time }}.\n\n{% endif %}"
                "{% if timeline %}Current target timeline: {{ timeline }}.\n\n{% endif %}"
                "{% if portfolio_or_link %}Reference link: {{ portfolio_or_link }}\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Please let me know if you have any updates, questions, or preferred next steps.{% endif %}\n\n"
                "{% endif %}"
                "{{ signature }}"
            ),
        },
        {
            "id": "follow_up.status_checkin",
            "name": "Polite Status Check-In",
            "description": "Low-pressure check-in to keep an open thread moving.",
            "subject": (
                "{% if project_or_topic %}Quick check-in on {{ project_or_topic }}"
                "{% elif role_title %}Checking in regarding {{ role_title }}"
                "{% else %}Quick check-in{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if tone == 'formal' %}"
                "I hope this message finds you well. I wanted to kindly check in on the status of {% if project_or_topic %}{{ project_or_topic }}{% elif role_title %}the {{ role_title }} application{% else %}my previous note{% endif %}."
                "{% elif tone == 'friendly' %}"
                "Just floating this back to the top of your inbox! Checking in on {% if project_or_topic %}{{ project_or_topic }}{% elif role_title %}{{ role_title }}{% else %}our last conversation{% endif %}."
                "{% else %}"
                "I wanted to check in on {% if project_or_topic %}{{ project_or_topic }}{% elif role_title %}the {{ role_title }} process{% else %}our previous discussion{% endif %} and see if anything else is needed from my side."
                "{% endif %}\n\n"
                "{% if tone != 'concise' and key_points %}"
                "For convenience, key details:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if timeline %}Please keep in mind our noted timeline of {{ timeline }}.\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Whenever you have a moment, a brief update would be greatly appreciated.{% endif %}\n\n"
                "{{ signature }}"
            ),
        },
    ],
    "sales_outreach": [
        {
            "id": "sales_outreach.value_prop",
            "name": "Value-Proposition Outreach",
            "description": "Concise outbound pitch focused on business outcomes and discovery.",
            "subject": (
                "{% if project_or_topic and recipient_company %}{{ project_or_topic }} for {{ recipient_company }}"
                "{% elif recipient_company %}Idea for {{ recipient_company }}"
                "{% elif project_or_topic %}Improving {{ project_or_topic }}"
                "{% else %}Exploring a potential fit{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if tone == 'concise' %}"
                "{% if sender_company %}At {{ sender_company }}, we{% else %}We{% endif %} help teams"
                "{% if recipient_company %} like {{ recipient_company }}{% endif %}"
                "{% if project_or_topic %} with {{ project_or_topic }}{% else %} streamline their workflows{% endif %}."
                "{% if skills_text %} Focus areas: {{ skills_text }}.{% endif %}"
                " Open to a quick call{% if proposed_date_time %} {{ proposed_date_time }}{% endif %}?\n\n"
                "{% else %}"
                "{% if tone == 'friendly' %}"
                "I've been keeping an eye on {% if recipient_company %}{{ recipient_company }}{% else %}your team's work{% endif %} and wanted to share a quick idea."
                "{% elif tone == 'formal' %}"
                "I am reaching out to introduce {% if sender_company %}{{ sender_company }}{% else %}our solution{% endif %} and explore how it may support {% if recipient_company %}{{ recipient_company }}{% else %}your organization{% endif %}."
                "{% else %}"
                "I am reaching out because {% if sender_company %}{{ sender_company }}{% else %}we{% endif %} work with teams"
                "{% if recipient_company %} like {{ recipient_company }}{% endif %}"
                " to address {% if project_or_topic %}{{ project_or_topic }}{% else %}operational efficiency and growth priorities{% endif %}."
                "{% endif %}\n\n"
                "{% if key_points %}"
                "Key outcomes we typically support:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% elif skills_text %}"
                "Our capabilities include {{ skills_text }}.\n\n"
                "{% endif %}"
                "{% if budget_or_pricing %}Indicative investment/scope: {{ budget_or_pricing }}.\n\n{% endif %}"
                "{% if portfolio_or_link %}Overview and examples: {{ portfolio_or_link }}\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Would you be open to a brief 15-minute conversation{% if proposed_date_time %} {{ proposed_date_time }}{% endif %} to see if this could be relevant to your goals?{% endif %}\n\n"
                "{% endif %}"
                "{{ signature }}"
            ),
        },
        {
            "id": "sales_outreach.problem_solution",
            "name": "Pain-Point & Intro Outreach",
            "description": "Leads with a customer challenge and offers a low-friction walkthrough.",
            "subject": (
                "{% if recipient_company %}Quick question for {{ recipient_company }}"
                "{% elif project_or_topic %}Solving {{ project_or_topic }}"
                "{% else %}Quick question regarding your workflow{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if project_or_topic %}"
                "Many teams we speak with mention challenges around {{ project_or_topic }}. "
                "{% else %}"
                "Teams scaling operations often run into friction with manual handoffs and slow turnaround times. "
                "{% endif %}"
                "{% if recipient_company %}Is that currently a priority for {{ recipient_company }}?{% else %}Is that something your team is currently looking to improve?{% endif %}\n\n"
                "{% if tone != 'concise' %}"
                "{% if sender_company %}{{ sender_company }} helps{% else %}We help{% endif %} organizations move faster without adding complexity"
                "{% if skills_text %}, especially across {{ skills_text }}{% endif %}.\n\n"
                "{% if key_points %}"
                "What teams appreciate most:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if timeline %}If relevant, we can typically onboard within {{ timeline }}.\n\n{% endif %}"
                "{% if portfolio_or_link %}Learn more here: {{ portfolio_or_link }}\n\n{% endif %}"
                "{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Happy to share a brief walkthrough or relevant case study—just reply if that would be useful.{% endif %}\n\n"
                "{{ signature }}"
            ),
        },
    ],
    "customer_support": [
        {
            "id": "customer_support.empathetic_update",
            "name": "Empathetic Support Update",
            "description": "Acknowledges the customer's issue empathetically without inventing account facts.",
            "subject": (
                "{% if project_or_topic %}Support update: {{ project_or_topic }}"
                "{% elif issue_summary %}Regarding your request: {{ issue_summary[:60] }}"
                "{% else %}Following up on your support request{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if tone == 'concise' %}"
                "Thank you for contacting support regarding {% if issue_summary %}{{ issue_summary }}{% elif project_or_topic %}{{ project_or_topic }}{% else %}your request{% endif %}. "
                "We are reviewing this and will share an update {% if timeline %}{{ timeline }}{% else %}as soon as possible{% endif %}.\n\n"
                "{% else %}"
                "{% if tone == 'friendly' %}"
                "Thanks for reaching out—I'm really sorry for the trouble you've run into!"
                "{% elif tone == 'formal' %}"
                "Thank you for contacting our support team. We sincerely apologize for the inconvenience you have experienced."
                "{% else %}"
                "Thank you for reaching out to us. We understand how frustrating this issue can be and appreciate your patience."
                "{% endif %}\n\n"
                "{% if issue_summary %}"
                "We have noted the issue you reported: {{ issue_summary }}\n\n"
                "{% elif project_or_topic %}"
                "We have noted your inquiry regarding {{ project_or_topic }}.\n\n"
                "{% endif %}"
                "{% if key_points %}"
                "Recommended steps / information needed:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if timeline %}Expected follow-up window: {{ timeline }}.\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Please reply with any relevant details (such as error messages, screenshots, or timestamps) so we can assist you accurately.{% endif %}\n\n"
                "{% endif %}"
                "{{ signature }}"
            ),
        },
        {
            "id": "customer_support.guided_resolution",
            "name": "Structured Investigation & Next Steps",
            "description": "Organizes status, requested diagnostics, and next update clearly.",
            "subject": (
                "{% if project_or_topic %}We're looking into {{ project_or_topic }}"
                "{% else %}Update on your support inquiry{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "We have received your message{% if recipient_company %} from {{ recipient_company }}{% endif %} "
                "regarding {% if issue_summary %}{{ issue_summary }}{% elif project_or_topic %}{{ project_or_topic }}{% else %}the issue you reported{% endif %}.\n\n"
                "{% if tone != 'concise' %}"
                "Next steps:\n"
                "{% if key_points %}"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}"
                "{% else %}"
                "- Our team is reviewing the details you shared.\n"
                "- Please share any error messages, steps to reproduce, or affected account reference if not already included.\n"
                "{% endif %}\n"
                "{% endif %}"
                "{% if timeline %}We aim to follow up {{ timeline }}.\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Please reply directly to this email if you notice any changes or have additional context to add.{% endif %}\n\n"
                "{{ signature }}"
            ),
        },
    ],
    "meeting_request": [
        {
            "id": "meeting_request.agenda_request",
            "name": "Agenda-Driven Request",
            "description": "Proposes a focused meeting with clear agenda points and timing.",
            "subject": (
                "{% if project_or_topic %}Meeting request: {{ project_or_topic }}"
                "{% elif recipient_company %}Meeting request with {{ recipient_company }}"
                "{% else %}Meeting Request{% endif %}"
                "{% if proposed_date_time %} ({{ proposed_date_time }}){% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if tone == 'concise' %}"
                "Would you be available to meet{% if proposed_date_time %} {{ proposed_date_time }}{% endif %} "
                "to discuss {% if project_or_topic %}{{ project_or_topic }}{% else %}next steps{% endif %}?"
                "{% if timeline %} Duration/window: {{ timeline }}.{% endif %}\n\n"
                "{% else %}"
                "{% if tone == 'formal' %}"
                "I would like to formally request a meeting to discuss {% if project_or_topic %}{{ project_or_topic }}{% else %}upcoming collaboration and next steps{% endif %}."
                "{% elif tone == 'friendly' %}"
                "Would love to catch up and talk through {% if project_or_topic %}{{ project_or_topic }}{% else %}a few ideas together{% endif %}!"
                "{% else %}"
                "I would like to schedule a meeting to discuss {% if project_or_topic %}{{ project_or_topic }}{% else %}our upcoming plans and next steps{% endif %}."
                "{% endif %}\n\n"
                "{% if key_points %}"
                "Proposed agenda:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if proposed_date_time %}Suggested time: {{ proposed_date_time }}.\n\n{% endif %}"
                "{% if timeline %}Timeframe / duration: {{ timeline }}.\n\n{% endif %}"
                "{% if portfolio_or_link %}Pre-read / link: {{ portfolio_or_link }}\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Please let me know if that works for you, or feel free to suggest an alternative time that suits your schedule.{% endif %}\n\n"
                "{% endif %}"
                "{{ signature }}"
            ),
        },
        {
            "id": "meeting_request.quick_sync",
            "name": "Quick Intro / Sync Request",
            "description": "Lightweight invitation ideal for intro calls and alignment check-ins.",
            "subject": (
                "{% if project_or_topic %}Quick sync on {{ project_or_topic }}?"
                "{% elif recipient_company %}Quick call — {{ recipient_company }}"
                "{% else %}Quick call this week?{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "Do you have {% if timeline %}{{ timeline }}{% else %}15–20 minutes{% endif %} "
                "{% if proposed_date_time %}{{ proposed_date_time }}{% else %}in the coming days{% endif %} "
                "for a brief call about {% if project_or_topic %}{{ project_or_topic }}{% else %}how we can align on next steps{% endif %}?\n\n"
                "{% if tone != 'concise' and key_points %}"
                "Topics to cover:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Just reply with a time slot that works best and I will send over a calendar invite.{% endif %}\n\n"
                "{{ signature }}"
            ),
        },
    ],
    "business_proposal": [
        {
            "id": "business_proposal.executive_summary",
            "name": "Executive Proposal Summary",
            "description": "Presents scope, commercial overview, and timeline concisely.",
            "subject": (
                "{% if project_or_topic and recipient_company %}Proposal: {{ project_or_topic }} for {{ recipient_company }}"
                "{% elif project_or_topic %}Business Proposal: {{ project_or_topic }}"
                "{% elif recipient_company %}Partnership Proposal for {{ recipient_company }}"
                "{% else %}Business Proposal{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if tone == 'concise' %}"
                "Sharing a proposal for {% if project_or_topic %}{{ project_or_topic }}{% else %}our proposed engagement{% endif %}"
                "{% if recipient_company %} with {{ recipient_company }}{% endif %}."
                "{% if budget_or_pricing %} Budget/Investment: {{ budget_or_pricing }}.{% endif %}"
                "{% if timeline %} Timeline: {{ timeline }}.{% endif %}\n\n"
                "Let me know when we can review scope and next steps.\n\n"
                "{% else %}"
                "{% if tone == 'formal' %}"
                "Please find below an overview of our proposal regarding {% if project_or_topic %}{{ project_or_topic }}{% else %}the proposed engagement{% endif %}"
                "{% if recipient_company %} for {{ recipient_company }}{% endif %}."
                "{% elif tone == 'friendly' %}"
                "I'm thrilled to share our proposal for {% if project_or_topic %}{{ project_or_topic }}{% else %}working together{% endif %}"
                "{% if recipient_company %} with {{ recipient_company }}{% endif %}!"
                "{% else %}"
                "Thank you for the opportunity to submit a proposal for {% if project_or_topic %}{{ project_or_topic }}{% else %}this initiative{% endif %}"
                "{% if recipient_company %} at {{ recipient_company }}{% endif %}."
                "{% endif %}\n\n"
                "{% if key_points %}"
                "Proposed scope & deliverables:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% elif skills_text %}"
                "Proposed focus areas: {{ skills_text }}.\n\n"
                "{% endif %}"
                "{% if budget_or_pricing %}Estimated investment: {{ budget_or_pricing }}.\n{% endif %}"
                "{% if timeline %}Proposed timeline: {{ timeline }}.\n{% endif %}"
                "{% if budget_or_pricing or timeline %}\n{% endif %}"
                "{% if portfolio_or_link %}Supporting document/link: {{ portfolio_or_link }}\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}I would be glad to walk through this proposal and adjust scope based on your feedback. Would you be available for a brief review call{% if proposed_date_time %} {{ proposed_date_time }}{% endif %}?{% endif %}\n\n"
                "{% endif %}"
                "{{ signature }}"
            ),
        },
        {
            "id": "business_proposal.phased_partnership",
            "name": "Phased Scope & Partnership",
            "description": "Frames collaboration as clear phases with commercial flexibility.",
            "subject": (
                "{% if recipient_company %}Phased Collaboration Plan — {{ recipient_company }}"
                "{% elif project_or_topic %}Collaboration Plan: {{ project_or_topic }}"
                "{% else %}Proposed Collaboration Plan{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "Following up on {% if project_or_topic %}{{ project_or_topic }}{% else %}our partnership discussion{% endif %}, "
                "here is a structured approach we recommend"
                "{% if recipient_company %} for {{ recipient_company }}{% endif %}:\n\n"
                "{% if key_points %}"
                "{% for point in key_points %}"
                "- Phase {{ loop.index }}: {{ point }}\n"
                "{% endfor %}\n"
                "{% else %}"
                "- Phase 1: Discovery and alignment on objectives and success metrics.\n"
                "- Phase 2: Implementation, testing, and stakeholder review.\n"
                "- Phase 3: Rollout, handover, and ongoing optimization.\n\n"
                "{% endif %}"
                "{% if tone != 'concise' %}"
                "{% if budget_or_pricing %}Commercial estimate: {{ budget_or_pricing }}.\n{% endif %}"
                "{% if timeline %}Target delivery window: {{ timeline }}.\n{% endif %}"
                "{% if budget_or_pricing or timeline %}\n{% endif %}"
                "{% if portfolio_or_link %}Additional reference: {{ portfolio_or_link }}\n\n{% endif %}"
                "{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Please let us know if this phased structure aligns with your priorities and when you'd like to discuss next steps.{% endif %}\n\n"
                "{{ signature }}"
            ),
        },
    ],
    "internship_application": [
        {
            "id": "internship_application.academic_fit",
            "name": "Academic & Skills Application",
            "description": "Highlights education, technical skills, and eagerness to learn.",
            "subject": (
                "{% if role_title and recipient_company %}Internship Application: {{ role_title }} — {{ recipient_company }}"
                "{% elif role_title %}Application for {{ role_title }} Internship"
                "{% elif recipient_company %}Internship Application — {{ recipient_company }}"
                "{% else %}Internship Application{% endif %}"
                "{% if sender_name %} | {{ sender_name }}{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if tone == 'concise' %}"
                "I am applying for {% if role_title %}the {{ role_title }} internship{% else %}an internship opportunity{% endif %}"
                "{% if recipient_company %} at {{ recipient_company }}{% endif %}."
                "{% if education_summary %} Background: {{ education_summary }}.{% endif %}"
                "{% if skills_text %} Skills: {{ skills_text }}.{% endif %}"
                "{% if timeline %} Availability: {{ timeline }}.{% endif %}\n\n"
                "{% if portfolio_or_link %}Portfolio/GitHub: {{ portfolio_or_link }}\n\n{% endif %}"
                "I would be grateful for the chance to contribute and learn from your team.\n\n"
                "{% else %}"
                "{% if tone == 'formal' %}"
                "I am writing to respectfully apply for {% if role_title %}the {{ role_title }} internship{% else %}an internship position{% endif %}"
                "{% if recipient_company %} at {{ recipient_company }}{% endif %}."
                "{% elif tone == 'friendly' %}"
                "I'd love to apply for {% if role_title %}the {{ role_title }} internship{% else %}an internship{% endif %}"
                "{% if recipient_company %} with {{ recipient_company }}{% endif %}!"
                "{% else %}"
                "I am writing to express my enthusiasm for {% if role_title %}the {{ role_title }} internship{% else %}an internship opportunity{% endif %}"
                "{% if recipient_company %} at {{ recipient_company }}{% endif %}."
                "{% endif %}\n\n"
                "{% if education_summary %}I am currently pursuing / hold {{ education_summary }}{% if sender_company %} at {{ sender_company }}{% endif %}. {% endif %}"
                "{% if skills_text %}I have built hands-on foundations in {{ skills_text }}.{% endif %}\n\n"
                "{% if project_or_topic %}One project I am particularly proud of is {{ project_or_topic }}.\n\n{% endif %}"
                "{% if key_points %}"
                "Key coursework and highlights:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if portfolio_or_link %}You can explore my projects and profile here: {{ portfolio_or_link }}\n\n{% endif %}"
                "{% if timeline %}I am available {{ timeline }}.\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}I would appreciate the opportunity to discuss how I can contribute to your team while continuing to grow. Thank you for your time and consideration.{% endif %}\n\n"
                "{% endif %}"
                "{{ signature }}"
            ),
        },
        {
            "id": "internship_application.project_pitch",
            "name": "Project-Driven Pitch",
            "description": "Opens with hands-on projects and portfolio links to stand out.",
            "subject": (
                "{% if sender_name and role_title %}{{ sender_name }} — {{ role_title }} Intern Applicant"
                "{% elif role_title %}{{ role_title }} Internship Inquiry{% if recipient_company %} ({{ recipient_company }}){% endif %}"
                "{% else %}Internship Inquiry{% if recipient_company %} — {{ recipient_company }}{% endif %}{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if project_or_topic %}"
                "I recently built {{ project_or_topic }}, and it sparked my interest in applying for "
                "{% if role_title %}the {{ role_title }} internship{% else %}an internship{% endif %}"
                "{% if recipient_company %} at {{ recipient_company }}{% endif %}."
                "{% else %}"
                "I am reaching out to express strong interest in {% if role_title %}the {{ role_title }} internship{% else %}an internship role{% endif %}"
                "{% if recipient_company %} at {{ recipient_company }}{% endif %}."
                "{% endif %}\n\n"
                "{% if education_summary %}Education: {{ education_summary }}{% if sender_company %}, {{ sender_company }}{% endif %}.\n{% endif %}"
                "{% if skills_text %}Technical/Core skills: {{ skills_text }}.\n{% endif %}"
                "{% if timeline %}Availability: {{ timeline }}.\n{% endif %}"
                "{% if education_summary or skills_text or timeline %}\n{% endif %}"
                "{% if tone != 'concise' and key_points %}"
                "Highlights:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if portfolio_or_link %}Projects & links: {{ portfolio_or_link }}\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Thank you for considering my application—I would be happy to share my resume or complete a short technical discussion anytime.{% endif %}\n\n"
                "{{ signature }}"
            ),
        },
    ],
    "thank_you": [
        {
            "id": "thank_you.post_meeting",
            "name": "Post-Interview / Meeting Thanks",
            "description": "Warm, specific thank-you referencing the conversation and next steps.",
            "subject": (
                "{% if project_or_topic %}Thank you — {{ project_or_topic }}"
                "{% elif role_title %}Thank you for the {{ role_title }} conversation"
                "{% elif recipient_company %}Thank you, {{ recipient_company }} team"
                "{% else %}Thank you for your time{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if tone == 'concise' %}"
                "Thank you for your time{% if role_title %} regarding the {{ role_title }} role{% endif %}{% if project_or_topic %} discussing {{ project_or_topic }}{% endif %}."
                " I appreciate the conversation and look forward to next steps.\n\n"
                "{% else %}"
                "{% if tone == 'formal' %}"
                "Thank you sincerely for taking the time to speak with me{% if role_title %} regarding the {{ role_title }} position{% endif %}{% if project_or_topic %} and {{ project_or_topic }}{% elif not role_title %} regarding our recent discussion{% endif %}."
                "{% elif tone == 'friendly' %}"
                "Thanks so much for chatting with me{% if role_title %} about the {{ role_title }} role{% endif %}{% if project_or_topic %}{% if role_title %} and {% else %} about {% endif %}{{ project_or_topic }}{% elif not role_title %} about everything today{% endif %}—I really enjoyed the conversation!"
                "{% else %}"
                "Thank you for taking the time to connect{% if role_title %} regarding the {{ role_title }} opportunity{% endif %}{% if project_or_topic %}{% if role_title %} and {% else %} about {% endif %}{{ project_or_topic }}{% elif not role_title %} about our recent conversation{% endif %}."
                "{% endif %}\n\n"
                "{% if key_points %}"
                "A few takeaways I appreciated:\n"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if skills_text %}I am even more excited about contributing with my background in {{ skills_text }}.\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Please let me know if there is any additional information I can share. I look forward to staying in touch.{% endif %}\n\n"
                "{% endif %}"
                "{{ signature }}"
            ),
        },
        {
            "id": "thank_you.appreciation_next_steps",
            "name": "Warm Appreciation & Next Steps",
            "description": "Concise expression of gratitude while keeping communication open.",
            "subject": (
                "{% if recipient_name %}Thank you, {{ recipient_name }}"
                "{% elif project_or_topic %}Appreciation regarding {{ project_or_topic }}"
                "{% else %}Thank you{% endif %}"
            ),
            "body": (
                "{{ greeting }}\n\n"
                "{% if tone == 'friendly' %}"
                "I just wanted to send a quick note to say a big thank you for {% if project_or_topic %}{{ project_or_topic }}{% else %}your support and time{% endif %}!"
                "{% elif tone == 'formal' %}"
                "Please accept my sincere appreciation for {% if project_or_topic %}{{ project_or_topic }}{% else %}your generous time and assistance{% endif %}."
                "{% else %}"
                "I wanted to share a quick note of thanks for {% if project_or_topic %}{{ project_or_topic }}{% else %}your time and support{% endif %}."
                "{% endif %}\n\n"
                "{% if tone != 'concise' and key_points %}"
                "{% for point in key_points %}"
                "- {{ point }}\n"
                "{% endfor %}\n"
                "{% endif %}"
                "{% if timeline %}I look forward to reconnecting {{ timeline }}.\n\n{% endif %}"
                "{% if call_to_action %}{{ call_to_action }}{% else %}Wishing you a great rest of the week, and please feel free to reach out anytime.{% endif %}\n\n"
                "{{ signature }}"
            ),
        },
    ],
}

# ---------------------------------------------------------------------------
# Field aliases for structured key-value input
# ---------------------------------------------------------------------------

_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "category": ("category", "email category", "type", "email type"),
    "tone": ("tone", "style", "voice"),
    "sender_name": ("sender", "sender name", "from", "from name", "my name", "candidate", "candidate name", "applicant", "name"),
    "sender_role": ("sender role", "my role", "my title", "current role", "designation", "title"),
    "sender_company": ("sender company", "my company", "university", "college", "school", "institute", "institution", "organization"),
    "sender_email": ("sender email", "from email", "my email"),
    "sender_phone": ("sender phone", "phone", "mobile", "contact number", "tel"),
    "recipient_name": ("recipient", "recipient name", "to name", "contact", "contact name", "hiring manager", "interviewer", "manager", "client", "customer"),
    "recipient_role": ("recipient role", "recipient title"),
    "recipient_company": ("recipient company", "company", "target company", "client company", "employer", "firm", "account"),
    "recipient_email": ("recipient email", "to", "to email", "email"),
    "role_title": ("role", "position", "job title", "job role", "internship", "internship role", "applying for"),
    "project_or_topic": ("topic", "subject", "subject context", "project", "initiative", "about", "regarding", "re", "context", "purpose", "proposal"),
    "issue_summary": ("issue", "problem", "support issue", "ticket", "complaint", "error", "concern"),
    "skills_or_highlights": ("skills", "skill", "tech stack", "technologies", "strengths", "capabilities", "highlights"),
    "experience_summary": ("experience", "background", "years of experience"),
    "education_summary": ("education", "degree", "course", "major", "academic background", "branch", "year"),
    "key_points": ("key points", "points", "agenda", "details", "deliverables", "scope", "notes", "takeaways", "steps", "highlights list", "requirements"),
    "proposed_date_time": ("date", "time", "date/time", "date and time", "when", "proposed time", "suggested time", "meeting time", "slot"),
    "budget_or_pricing": ("budget", "pricing", "price", "cost", "investment", "quote", "fee", "rate"),
    "timeline": ("timeline", "duration", "availability", "available", "start date", "deadline", "timeframe", "when available"),
    "portfolio_or_link": ("portfolio", "link", "url", "github", "linkedin", "website", "profile"),
    "call_to_action": ("cta", "call to action", "next step", "next steps", "ask", "request"),
}

_URL_RE = re.compile(
    r"(?:https?://[^\s,)>]+|(?:www\.|github\.com/|linkedin\.com/in/)[^\s,)>]+)",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s\-]?)?(?:\(\d{2,4}\)[\s\-]?)?\d{3,5}[\s\-]\d{4,6}\b|\+91[\s\-]?\d{10}\b")
_BUDGET_RE = re.compile(
    r"(?:₹|Rs\.?|INR|\$|USD|€|EUR|£|GBP)\s*\d[\d,]*(?:\.\d+)?\s*(?:crores?|cr\.?|lakhs?|lacs?|millions?|mn|k|m|L)?(?:\s*(?:-|–|to)\s*(?:₹|Rs\.?|INR|\$|USD|€|EUR|£|GBP)?\s*\d[\d,]*(?:\.\d+)?\s*(?:crores?|cr\.?|lakhs?|lacs?|millions?|mn|k|m|L)?)?"
    r"|\b\d+(?:\.\d+)?\s*(?:crores?|cr\.?|lakhs?|lacs?)\b",
    re.IGNORECASE,
)

_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("internship_application", ("internship", "intern position", "intern role", "summer intern", "winter intern", "student applying")),
    ("thank_you", ("thank you", "thank-you", "thanks for", "appreciate your time", "grateful for", "post-interview thanks")),
    ("customer_support", ("support", "ticket", "cannot log in", "can't log in", "broken", "refund", "invoice issue", "error", "bug", "troubleshoot", "helpdesk", "customer complaint", "apologize")),
    ("business_proposal", ("proposal", "partnership", "scope of work", "deliverables", "sow", "commercial", "engagement", "rfp", "quotation", "pitch deck")),
    ("meeting_request", ("meeting", "schedule a call", "book a call", "calendar", "quick sync", "catch up", "agenda", "zoom", "google meet", "available on")),
    ("sales_outreach", ("outreach", "cold email", "prospect", "sales", "pitch", "demo", "our product", "our platform", "help your team", "lead")),
    ("job_application", ("job application", "applying for", "apply for", "position of", "role of", "resume", "cv", "hiring manager", "cover letter", "vacancy", "opening")),
    ("follow_up", ("follow up", "follow-up", "following up", "check in", "checking in", "circle back", "status update", "no response", "last week's call")),
)

_TONE_ALIASES: dict[str, str] = {
    "professional": "professional",
    "pro": "professional",
    "standard": "professional",
    "neutral": "professional",
    "formal": "formal",
    "executive": "formal",
    "respectful": "formal",
    "official": "formal",
    "friendly": "friendly",
    "warm": "friendly",
    "casual": "friendly",
    "conversational": "friendly",
    "concise": "concise",
    "short": "concise",
    "brief": "concise",
    "direct": "concise",
}

_NAME_STOPWORDS = {
    "a", "an", "the", "i", "we", "our", "you", "your", "team", "hiring", "sales",
    "support", "manager", "director", "engineer", "developer", "student", "hi",
    "hello", "dear", "thanks", "thank", "regards", "best", "warm", "please",
    "write", "draft", "create", "send", "make", "need", "want", "looking",
    "applying", "interested", "following", "meeting", "proposal", "internship",
    "email", "formal", "friendly", "concise", "professional", "monday", "tuesday",
    "wednesday", "thursday", "friday", "saturday", "sunday", "tomorrow", "today",
    "next", "this", "at", "for", "with", "about", "regarding",
}


def draft_email(
    prompt_input: Any,
    category: str | None = None,
    tone: str | None = None,
    template_index: int | None = None,
) -> dict[str, Any]:
    """Generate a dynamic email draft using Jinja2 templates and rule-based extraction."""
    raw_text = _normalize_input(prompt_input)
    kv = _parse_key_values(raw_text)

    resolved_category = _resolve_category(category, kv, raw_text)
    resolved_tone = _resolve_tone(tone, kv, raw_text)
    extracted = _extract_fields(raw_text, kv, resolved_category)

    templates = _EMAIL_TEMPLATES[resolved_category]
    idx = 0 if template_index is None else int(template_index) % len(templates)
    selected_template = templates[idx]

    greeting = _build_greeting(resolved_category, resolved_tone, extracted)
    signature = _build_signature(resolved_tone, extracted)
    skills_list = extracted["skills_or_highlights"]
    skills_text = _join_human(skills_list)

    context = {
        **extracted,
        "tone": resolved_tone,
        "category": resolved_category,
        "category_label": EMAIL_CATEGORIES[resolved_category],
        "greeting": greeting,
        "signature": signature,
        "skills_text": skills_text,
    }

    subject = _clean_rendered(_ENV.from_string(selected_template["subject"]).render(**context)).replace("\n", " ")
    body = _clean_rendered(_ENV.from_string(selected_template["body"]).render(**context))

    recipient_email = extracted.get("recipient_email") or ""
    gmail_url = _build_gmail_compose_url(recipient_email, subject, body)
    missing_fields = _compute_missing_fields(resolved_category, extracted)

    return {
        "type": "email_draft",
        "engine": "jinja2_template",
        "method": "Dynamic Jinja2 template engine with rule-based extraction (no AI API)",
        "ai_generated": False,
        "template_generated": True,
        "sent": False,
        "auto_sent": False,
        "category": resolved_category,
        "category_label": EMAIL_CATEGORIES[resolved_category],
        "tone": resolved_tone,
        "template_id": selected_template["id"],
        "template_name": selected_template["name"],
        "template_index": idx,
        "available_templates": [
            {
                "index": i,
                "id": tpl["id"],
                "name": tpl["name"],
                "description": tpl["description"],
            }
            for i, tpl in enumerate(templates)
        ],
        "email": {
            "to": recipient_email,
            "to_name": extracted.get("recipient_name") or "",
            "subject": subject,
            "body": body,
        },
        "extracted": extracted,
        "missing_fields": missing_fields,
        "gmail_compose_url": gmail_url,
        "notice": (
            "Template-generated using Python and Jinja2 from your input. "
            "This email draft is NOT AI-generated and has NOT been sent automatically."
        ),
    }


def list_email_templates() -> dict[str, Any]:
    """Return metadata for all supported email categories, tones, and templates."""
    return {
        "categories": [
            {
                "id": cat_id,
                "label": label,
                "templates": [
                    {"index": i, "id": tpl["id"], "name": tpl["name"], "description": tpl["description"]}
                    for i, tpl in enumerate(_EMAIL_TEMPLATES[cat_id])
                ],
            }
            for cat_id, label in EMAIL_CATEGORIES.items()
        ],
        "tones": list(EMAIL_TONES),
    }


def _normalize_input(value: Any) -> str:
    if isinstance(value, str):
        return value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if isinstance(value, dict):
        return "\n".join(
            f"{str(k).replace('_', ' ').strip()}: {v}"
            for k, v in value.items()
            if v is not None and str(v).strip()
        )
    if value is None:
        return ""
    return str(value).strip()


def _parse_key_values(text: str) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for canonical, aliases in _FIELD_ALIASES.items():
        for alias in aliases:
            lookup[alias] = canonical

    parsed: dict[str, str] = {}
    # 1. Line-oriented key: value pairs
    for raw_line in text.splitlines():
        line = re.sub(r"^\s*[-*•]\s*", "", raw_line).strip()
        if ":" not in line:
            continue
        match = re.match(r"^([A-Za-z][A-Za-z0-9 /\-]{1,32}?)\s*:\s*(.+)$", line)
        if not match:
            continue
        key = re.sub(r"\s+", " ", match.group(1).strip().lower())
        val = match.group(2).strip()
        if not val or val.lower() in {"n/a", "na", "none", "null", "-", "tbd"}:
            continue
        canonical = lookup.get(key)
        if canonical and canonical not in parsed:
            # Guard against multiple inline "Key: Value" segments packed on a single line
            next_alias_re = _inline_alias_boundary_re()
            split_pos = next_alias_re.search(val)
            if split_pos:
                val = val[:split_pos.start()].strip().rstrip(".")
            if val:
                parsed[canonical] = val

    # 2. Inline sentence-separated "Key: Value." pairs (e.g., "... Sender: Dev. Skills: Python, SQL.")
    alias_pattern = "|".join(re.escape(a) for a in sorted(lookup.keys(), key=len, reverse=True))
    boundary_re = _inline_alias_boundary_re()
    key_finder = re.compile(
        rf"(?:^|(?<=[.!?;]\s)|\n)\s*(?P<key>{alias_pattern})\s*:\s*",
        re.IGNORECASE,
    )
    matches = list(key_finder.finditer(text))
    for i, match in enumerate(matches):
        key = re.sub(r"\s+", " ", match.group("key").strip().lower())
        canonical = lookup.get(key)
        if not canonical or canonical in parsed:
            continue
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        val = text[start:end].strip()
        if "\n" in val:
            val = val.split("\n", 1)[0].strip()
        next_match = boundary_re.search(val)
        if next_match:
            val = val[:next_match.start()].strip()
        # For single-sentence values (except key_points/deliverables/notes), stop at sentence end
        if canonical not in {"key_points", "call_to_action", "issue_summary"}:
            sent_end = re.search(r"\.\s+(?=[A-Z])", val)
            if sent_end:
                val = val[:sent_end.start()].strip()
        val = val.rstrip(".,;") if not val.startswith("http") else val.rstrip(".,;")
        if val and val.lower() not in {"n/a", "na", "none", "null", "-", "tbd"}:
            parsed[canonical] = val

    return parsed


def _inline_alias_boundary_re() -> re.Pattern[str]:
    all_aliases = sorted(
        {alias for aliases in _FIELD_ALIASES.values() for alias in aliases},
        key=len,
        reverse=True,
    )
    alias_group = "|".join(re.escape(a) for a in all_aliases)
    return re.compile(rf"(?<=[.!?;]\s)(?:{alias_group})\s*:", re.IGNORECASE)


def _resolve_category(explicit: str | None, kv: dict[str, str], text: str) -> str:
    for candidate in (explicit, kv.get("category")):
        if not candidate:
            continue
        norm = candidate.strip().lower().replace("-", "_").replace(" ", "_")
        if norm in {"auto", ""}:
            continue
        if norm in EMAIL_CATEGORIES:
            return norm
        # Partial friendly match (e.g. "Job applications" -> "job_application")
        for cat_id, label in EMAIL_CATEGORIES.items():
            if norm.rstrip("s") == cat_id.rstrip("s") or norm in label.lower().replace(" ", "_"):
                return cat_id

    low = text.lower()
    for cat_id, keywords in _CATEGORY_KEYWORDS:
        if any(kw in low for kw in keywords):
            return cat_id
    return "follow_up"


def _resolve_tone(explicit: str | None, kv: dict[str, str], text: str) -> str:
    for candidate in (explicit, kv.get("tone")):
        if not candidate:
            continue
        norm = candidate.strip().lower()
        if norm in {"auto", ""}:
            continue
        if norm in _TONE_ALIASES:
            return _TONE_ALIASES[norm]

    low = text.lower()
    for pattern, mapped in (
        (r"\b(?:concise|short|brief|to the point)\s+tone\b|\bkeep\s+it\s+(?:short|brief|concise)\b", "concise"),
        (r"\b(?:formal|executive|official)\s+tone\b|\bwrite\s+formally\b", "formal"),
        (r"\b(?:friendly|warm|casual)\s+tone\b", "friendly"),
        (r"\bprofessional\s+tone\b", "professional"),
    ):
        if re.search(pattern, low):
            return mapped
    return "professional"


def _clean(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", value).strip(" \t\n.,;:|-–—")
    return cleaned or None


def _is_plausible_name(candidate: str) -> bool:
    words = candidate.split()
    if not (1 <= len(words) <= 4):
        return False
    if any(w.lower() in _NAME_STOPWORDS for w in words):
        return False
    if any(ch.isdigit() for ch in candidate):
        return False
    return all(re.fullmatch(r"[A-Za-z][A-Za-z'.\-]*", w) for w in words)


def _extract_fields(text: str, kv: dict[str, str], category: str) -> dict[str, Any]:
    # Emails
    recipient_email = _clean_email(kv.get("recipient_email"))
    sender_email = _clean_email(kv.get("sender_email"))
    if not recipient_email or not sender_email:
        found_emails = _EMAIL_RE.findall(text)
        for email in found_emails:
            if email == sender_email or email == recipient_email:
                continue
            window = text[max(0, text.find(email) - 30):text.find(email)].lower()
            if not sender_email and re.search(r"(?:my\s+email|from|reply\s+to|reach\s+me)", window):
                sender_email = email
            elif not recipient_email:
                recipient_email = email
            elif not sender_email:
                sender_email = email

    # Phone
    sender_phone = _clean(kv.get("sender_phone"))
    if not sender_phone:
        phone_match = _PHONE_RE.search(text)
        if phone_match:
            sender_phone = _clean(phone_match.group(0))

    # Portfolio / link
    portfolio_or_link = _clean(kv.get("portfolio_or_link"))
    if not portfolio_or_link:
        url_match = _URL_RE.search(text)
        if url_match:
            portfolio_or_link = url_match.group(0).rstrip(".,;)")

    # Sender name
    sender_name = _clean(kv.get("sender_name"))
    if sender_name and "@" in sender_name:
        sender_name = None
    if not sender_name:
        for pat in (
            r"\b(?:I am|I'm|my name is|this is|from)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b",
            r"(?:regards|sincerely|best|thanks)[,!\s]*\n\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b",
        ):
            m = re.search(pat, text, re.IGNORECASE if "regards" in pat else 0)
            if m and _is_plausible_name(m.group(1)):
                sender_name = _clean(m.group(1))
                break

    # Recipient name (keep name capture case-sensitive so lowercase words like "at" never get absorbed)
    recipient_name = _clean(kv.get("recipient_name"))
    if recipient_name and "@" in recipient_name:
        recipient_name = None
    if not recipient_name:
        rec_match = re.search(
            r"\b(?i:follow\s+up\s+with|thank\s+you\s+(?:email\s+)?to|meeting\s+request\s+(?:to|with)|"
            r"reply\s+to|write\s+to|email\s+to|emailing|sending\s+to|addressed\s+to|dear|to)\s+"
            r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b",
            text,
        )
        if rec_match:
            cand = _clean(rec_match.group(1))
            if cand and _is_plausible_name(cand) and (not sender_name or cand.lower() != sender_name.lower()):
                recipient_name = cand

    # Sender role
    sender_role = _clean(kv.get("sender_role"))
    if not sender_role:
        m = re.search(
            r"\b(?:working\s+as\s+(?:a|an)\s+|I'm\s+(?:a|an)\s+|I\s+am\s+(?:a|an)\s+)"
            r"([A-Za-z][A-Za-z0-9 /\-&]{2,40}?)(?=\s+(?:at|with|from|in|who|seeking|applying|with\s+\d)\b|[.,\n]|$)",
            text,
            re.IGNORECASE,
        )
        if m:
            candidate = _clean(m.group(1))
            if candidate and not re.search(r"^(?:student|final[- ]year)\b", candidate, re.IGNORECASE):
                sender_role = candidate

    # Recipient company / sender company
    recipient_company = _clean(kv.get("recipient_company"))
    sender_company = _clean(kv.get("sender_company"))
    if not recipient_company:
        company_patterns = (
            r"\b(?:applying\s+(?:to|at)|internship\s+at|role\s+at|position\s+at|job\s+at|interview\s+(?:at|with)|"
            r"meeting\s+with|proposal\s+(?:for|to)|reaching\s+out\s+to|outreach\s+to|pitching|at)\s+"
            r"([A-Z][A-Za-z0-9&'\-]*(?:\s+(?:[A-Z][A-Za-z0-9&'\-]*|&|and|Pvt\.?|Ltd\.?|LLP|Inc\.?)){0,4})",
            r"\b([A-Z][A-Za-z0-9&'\-]*(?:\s+[A-Z][A-Za-z0-9&'\-]*){0,3}\s+(?:Pvt\.?\s*Ltd\.?|Private\s+Limited|Limited|Ltd\.?|LLP|LLC|Inc\.?|Corp\.?|Technologies|Solutions|Systems|Analytics|Labs|Group|Bank|Fintech))\b",
        )
        for pat in company_patterns:
            m = re.search(pat, text)
            if m:
                cand = _clean(re.split(r"\.\s+|\s+(?:for|as|in|about|regarding|to\s+discuss|who|with|is|after|before)\b", m.group(1), maxsplit=1)[0])
                if cand and cand.lower() not in {"the", "a", "an", "my", "our", "your"} and cand != sender_name and cand != recipient_name:
                    recipient_company = cand
                    break

    # Role title (for job / internship / thank-you)
    role_title = _clean(kv.get("role_title"))
    if not role_title and category in {"job_application", "internship_application", "thank_you"}:
        role_match = re.search(
            r"\b(?:applying\s+for|application\s+for|interview\s+for|interested\s+in|position\s+of|role\s+of|after\s+the|for\s+the)\s+"
            r"(?:the\s+|a\s+|an\s+)?([A-Za-z0-9+#./\-]+(?:\s+[A-Za-z0-9+#./\-]+){0,4}?)\s+"
            r"(?:position|role|internship|intern|interview|opening|opportunity|job)\b",
            text,
            re.IGNORECASE,
        )
        if role_match:
            cand = _clean(role_match.group(1))
            if cand and cand.lower() not in {"this", "that", "open", "an", "the", "a"}:
                role_title = cand

    # Experience summary
    experience_summary = _clean(kv.get("experience_summary"))
    if not experience_summary:
        exp_match = re.search(
            r"\b(\d+\+?\s+years?\s+(?:of\s+)?(?:experience(?:\s+(?:in|with)\s+[A-Za-z0-9+#., /\-]+)?|as\s+[A-Za-z ]+))",
            text,
            re.IGNORECASE,
        )
        if exp_match:
            experience_summary = _clean(re.split(r"[.,;\n]|\band\s+(?:I|we|looking|seeking)\b", exp_match.group(1), maxsplit=1)[0])

    # Education summary
    education_summary = _clean(kv.get("education_summary"))
    if not education_summary:
        edu_match = re.search(
            r"\b((?:final[-\s]year|third[-\s]year|second[-\s]year|first[-\s]year|\d+(?:st|nd|rd|th)[-\s]year)?\s*"
            r"(?:B\.?\s*Tech|M\.?\s*Tech|B\.?\s*E\.?|M\.?\s*E\.?|B\.?\s*Sc\.?|M\.?\s*Sc\.?|BCA|MCA|MBA|BBA|B\.?\s*Com|Ph\.?\s*D|Bachelor(?:'s)?|Master(?:'s)?)"
            r"(?:\s+(?:in|of)\s+[A-Za-z& ]{2,35})?(?:\s+student)?)",
            text,
            re.IGNORECASE,
        )
        if edu_match:
            education_summary = _clean(edu_match.group(1))

    # Skills / highlights
    skills_raw = kv.get("skills_or_highlights")
    skills_list: list[str] = []
    if skills_raw:
        skills_list = [_clean(s) for s in re.split(r"[,;\n•|]+|\band\b", skills_raw) if _clean(s)]
    else:
        skill_match = re.search(
            r"\b(?:skills?\s+(?:in|include|are)|proficient\s+in|experienced\s+(?:in|with)|skilled\s+in|tech\s+stack(?:\s+is)?|familiar\s+with)\s+([^.\n]+)",
            text,
            re.IGNORECASE,
        )
        if skill_match:
            skills_list = [
                _clean(s)
                for s in re.split(r"[,;|]+|\band\b", skill_match.group(1))
                if _clean(s) and len(_clean(s)) <= 40
            ]
    skills_list = list(dict.fromkeys(s for s in skills_list if s))[:8]

    # Issue summary (support)
    issue_summary = _clean(kv.get("issue_summary"))
    if not issue_summary and category == "customer_support":
        issue_match = re.search(
            r"\b(?:issue(?:\s+is|:)?|problem(?:\s+is|:)?|unable\s+to|cannot|can't|error\s+with|failed\s+to|refund\s+for|regarding)\s+([^.\n]{8,180})",
            text,
            re.IGNORECASE,
        )
        if issue_match:
            issue_summary = _clean(issue_match.group(1))

    # Proposed date/time
    proposed_date_time = _clean(kv.get("proposed_date_time"))
    if not proposed_date_time:
        dt_match = re.search(
            r"\b((?:on\s+)?(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|tomorrow|next\s+week|this\s+week|"
            r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2})"
            r"(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:AM|PM|am|pm|IST|EST|PST|UTC)?)?)",
            text,
        )
        if dt_match:
            proposed_date_time = _clean(dt_match.group(1))

    # Budget / pricing
    budget_or_pricing = _clean(kv.get("budget_or_pricing"))
    if not budget_or_pricing:
        bm = _BUDGET_RE.search(text)
        if bm:
            budget_or_pricing = _clean(bm.group(0))

    # Timeline / availability
    timeline = _clean(kv.get("timeline"))
    if not timeline:
        tm = re.search(
            r"\b((?:within\s+\d+(?:\s*(?:-|–|to)\s*\d+)?\s*(?:days?|weeks?|months?)|"
            r"(?:available\s+(?:from|starting|immediately|in)\s+[^.,;\n]{3,35})|"
            r"(?:starting\s+(?:in\s+)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*(?:\s+\d{4})?)|"
            r"\d+\s*(?:minutes?|mins?|hours?|hrs?|weeks?|months?)))",
            text,
            re.IGNORECASE,
        )
        if tm:
            timeline = _clean(tm.group(1))

    # Project / topic
    project_or_topic = _clean(kv.get("project_or_topic"))
    if not project_or_topic:
        topic_match = re.search(
            r"\b(?:about|regarding|discussing|discuss|project\s+(?:on|called|named)|built|working\s+on|help(?:ing)?\s+with)\s+"
            r"([^.,;\n]{5,110})",
            text,
            re.IGNORECASE,
        )
        if topic_match:
            cand = _clean(re.sub(r"^the\s+", "", topic_match.group(1).strip(), flags=re.IGNORECASE))
            if cand and not re.match(r"^(?:this|that|it|them|you|me|a\s+call|a\s+meeting)\b$", cand, re.IGNORECASE):
                project_or_topic = cand

    # Call to action
    call_to_action = _clean(kv.get("call_to_action"))

    # Key points
    key_points: list[str] = []
    if "key_points" in kv:
        key_points = [
            _clean(p.lstrip("-*• "))
            for p in re.split(r"[;\n]+|\s+\|\s+", kv["key_points"])
            if _clean(p.lstrip("-*• "))
        ]
    else:
        bullet_lines = [
            _clean(re.sub(r"^\s*[-*•]\s*", "", ln))
            for ln in text.splitlines()
            if re.match(r"^\s*[-*•]\s+", ln) and ":" not in ln[:22]
        ]
        key_points = [b for b in bullet_lines if b][:5]

    return {
        "sender_name": sender_name,
        "sender_role": sender_role,
        "sender_company": sender_company,
        "sender_email": sender_email,
        "sender_phone": sender_phone,
        "recipient_name": recipient_name,
        "recipient_role": _clean(kv.get("recipient_role")),
        "recipient_company": recipient_company,
        "recipient_email": recipient_email,
        "role_title": role_title,
        "project_or_topic": project_or_topic,
        "issue_summary": issue_summary,
        "skills_or_highlights": skills_list,
        "experience_summary": experience_summary,
        "education_summary": education_summary,
        "key_points": key_points,
        "proposed_date_time": proposed_date_time,
        "budget_or_pricing": budget_or_pricing,
        "timeline": timeline,
        "portfolio_or_link": portfolio_or_link,
        "call_to_action": call_to_action,
    }


def _clean_email(value: str | None) -> str | None:
    if not value:
        return None
    m = _EMAIL_RE.search(value)
    return m.group(0) if m else None


def _build_greeting(category: str, tone: str, extracted: dict[str, Any]) -> str:
    name = extracted.get("recipient_name")
    if name:
        first = name.split()[0]
        if tone == "formal":
            return f"Dear {name},"
        if tone == "friendly":
            return f"Hi {first},"
        if tone == "concise":
            return f"Hi {first},"
        return f"Dear {name},"

    if category in {"job_application", "internship_application"}:
        company = extracted.get("recipient_company")
        if company:
            return f"Dear {company} Hiring Team," if tone != "friendly" else f"Hi {company} Team,"
        return "Dear Hiring Team," if tone != "friendly" else "Hi Hiring Team,"

    if category == "customer_support":
        return "Dear Customer," if tone == "formal" else "Hi there,"

    company = extracted.get("recipient_company")
    if company:
        return f"Dear {company} Team," if tone == "formal" else f"Hi {company} Team,"
    return "Hello," if tone != "friendly" else "Hi there,"


def _build_signature(tone: str, extracted: dict[str, Any]) -> str:
    if tone == "formal":
        signoff = "Sincerely,"
    elif tone == "friendly":
        signoff = "Warm regards,"
    elif tone == "concise":
        signoff = "Best,"
    else:
        signoff = "Best regards,"

    lines = [signoff]
    if extracted.get("sender_name"):
        lines.append(extracted["sender_name"])
    role_parts = [p for p in (extracted.get("sender_role"), extracted.get("sender_company")) if p]
    if role_parts:
        lines.append(" | ".join(role_parts))
    contact_parts = [p for p in (extracted.get("sender_email"), extracted.get("sender_phone")) if p]
    if contact_parts:
        lines.append(" · ".join(contact_parts))
    return "\n".join(lines)


def _join_human(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return f"{', '.join(items[:-1])}, and {items[-1]}"


def _clean_rendered(text: str) -> str:
    cleaned_lines = [line.rstrip() for line in text.splitlines()]
    joined = "\n".join(cleaned_lines)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    joined = re.sub(r"([.!?])\n((?:Best regards|Warm regards|Sincerely|Best),)", r"\1\n\n\2", joined)
    return joined.strip()


def _build_gmail_compose_url(to_email: str, subject: str, body: str) -> str:
    # Keep URL within safe browser length limits (~1900-2000 chars recommended)
    encoded_body = body if len(body) <= 1400 else body[:1390].rstrip() + "…"
    params = [
        "view=cm",
        "fs=1",
    ]
    if to_email:
        params.append(f"to={quote(to_email, safe='')}")
    if subject:
        params.append(f"su={quote(subject, safe='')}")
    if encoded_body:
        params.append(f"body={quote(encoded_body, safe='')}")
    return f"https://mail.google.com/mail/?{'&'.join(params)}"


def _compute_missing_fields(category: str, extracted: dict[str, Any]) -> list[dict[str, str]]:
    recommended_by_category: dict[str, tuple[tuple[str, str], ...]] = {
        "job_application": (
            ("role_title", "Target role title"),
            ("recipient_company", "Company name"),
            ("sender_name", "Sender name"),
            ("experience_summary", "Experience summary"),
            ("skills_or_highlights", "Skills or strengths"),
        ),
        "internship_application": (
            ("role_title", "Internship role title"),
            ("recipient_company", "Company name"),
            ("sender_name", "Candidate name"),
            ("education_summary", "Education details"),
            ("skills_or_highlights", "Skills"),
        ),
        "follow_up": (
            ("recipient_name", "Recipient name"),
            ("project_or_topic", "Topic or previous conversation"),
            ("sender_name", "Sender name"),
        ),
        "sales_outreach": (
            ("recipient_company", "Prospect company"),
            ("project_or_topic", "Value proposition or problem"),
            ("sender_name", "Sender name"),
            ("sender_company", "Your company"),
        ),
        "customer_support": (
            ("issue_summary", "Issue description"),
            ("recipient_name", "Customer name"),
            ("timeline", "Expected follow-up timeframe"),
        ),
        "meeting_request": (
            ("recipient_name", "Recipient name"),
            ("project_or_topic", "Meeting topic / agenda"),
            ("proposed_date_time", "Proposed date & time"),
            ("sender_name", "Sender name"),
        ),
        "business_proposal": (
            ("recipient_company", "Client company"),
            ("project_or_topic", "Proposal scope / title"),
            ("budget_or_pricing", "Estimated pricing / budget"),
            ("timeline", "Delivery timeline"),
            ("sender_name", "Sender name"),
        ),
        "thank_you": (
            ("recipient_name", "Recipient name"),
            ("project_or_topic", "Reason / meeting context"),
            ("sender_name", "Sender name"),
        ),
    }

    missing: list[dict[str, str]] = []
    for key, label in recommended_by_category.get(category, ()):
        val = extracted.get(key)
        if not val:
            missing.append({
                "field": key,
                "label": label,
                "suggestion": f"Add '{label}' to further personalize this {EMAIL_CATEGORIES[category].lower()}.",
            })
    return missing
