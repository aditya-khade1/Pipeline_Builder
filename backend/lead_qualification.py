import copy
import csv
import io
import re
from typing import Any


DEFAULT_SCORING_CONFIG: dict[str, Any] = {
    "weights": {
        "budget": 25,
        "authority": 25,
        "need": 25,
        "timeline": 25,
    },
    "classification_thresholds": {
        "hot_min": 80,
        "warm_min": 50,
    },
    "budget_thresholds_inr": {
        "high": 2_000_000,   # >= ₹20 lakh
        "medium": 500_000,   # >= ₹5 lakh
        "low": 100_000,      # >= ₹1 lakh
        "minimal": 1,        # > ₹0
    },
    "fx_to_inr": {
        "INR": 1.0,
        "USD": 84.0,
        "EUR": 91.0,
        "GBP": 106.0,
    },
}

_REQUIRED_CUSTOMER_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("customer_name", "Customer name", "low"),
    ("company_name", "Company name", "medium"),
    ("location", "Location", "low"),
    ("designation", "Designation", "medium"),
    ("company_size", "Company size", "medium"),
    ("budget", "Budget", "high"),
    ("purchase_timeline", "Purchase timeline", "high"),
    ("decision_making_authority", "Decision-making authority", "high"),
    ("business_requirements", "Business requirements", "high"),
    ("interest_level", "Interest level", "medium"),
)

_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "customer_name": (
        "customer name",
        "lead name",
        "contact name",
        "full name",
        "prospect name",
        "name",
        "contact",
        "prospect",
        "from",
        "sender",
    ),
    "company_name": (
        "company name",
        "organization name",
        "organisation name",
        "company",
        "organization",
        "organisation",
        "org",
        "firm",
        "business",
        "account",
    ),
    "location": (
        "location",
        "city",
        "region",
        "headquarters",
        "hq",
        "office location",
        "office",
        "country",
        "address",
        "based in",
    ),
    "designation": (
        "designation",
        "job title",
        "title",
        "role",
        "position",
    ),
    "company_size": (
        "company size",
        "organization size",
        "organisation size",
        "team size",
        "employees",
        "employee count",
        "headcount",
        "staff size",
        "size",
    ),
    "budget": (
        "estimated budget",
        "allocated budget",
        "annual budget",
        "approved budget",
        "approx budget",
        "approximate budget",
        "target budget",
        "budget range",
        "budget",
        "investment",
        "spend",
        "price range",
        "funding",
    ),
    "purchase_timeline": (
        "purchase timeline",
        "expected timeline",
        "implementation timeline",
        "decision timeline",
        "target timeline",
        "timeline",
        "timeframe",
        "go live",
        "go-live",
        "target date",
        "start date",
    ),
    "decision_making_authority": (
        "decision-making authority",
        "decision making authority",
        "decision authority",
        "buying authority",
        "buying role",
        "decision maker",
        "authority",
        "approval process",
        "approval",
        "sign-off",
        "sign off",
    ),
    "business_requirements": (
        "business requirements",
        "business requirement",
        "requirements",
        "requirement",
        "business needs",
        "needs",
        "need",
        "pain points",
        "challenges",
        "problem statement",
        "problem",
        "objectives",
        "objective",
        "goals",
        "goal",
        "use case",
        "scope",
        "looking for",
    ),
    "interest_level": (
        "interest level",
        "interest",
        "buying intent",
        "intent",
        "urgency",
        "priority",
        "engagement level",
        "engagement",
    ),
}

_KNOWN_LOCATIONS: tuple[str, ...] = (
    "Bengaluru",
    "Bangalore",
    "Mumbai",
    "Navi Mumbai",
    "Pune",
    "Hyderabad",
    "Chennai",
    "New Delhi",
    "Delhi NCR",
    "Delhi",
    "Gurugram",
    "Gurgaon",
    "Noida",
    "Greater Noida",
    "Kolkata",
    "Ahmedabad",
    "Jaipur",
    "Kochi",
    "Cochin",
    "Indore",
    "Surat",
    "Chandigarh",
    "Coimbatore",
    "Vadodara",
    "Nagpur",
    "Lucknow",
    "Bhubaneswar",
    "Thiruvananthapuram",
    "Trivandrum",
    "Visakhapatnam",
    "Mysuru",
    "Mysore",
    "Bhopal",
    "Patna",
    "Thane",
    "Nashik",
    "Mangaluru",
    "Madurai",
    "Maharashtra",
    "Karnataka",
    "Tamil Nadu",
    "Telangana",
    "Andhra Pradesh",
    "Gujarat",
    "Rajasthan",
    "Uttar Pradesh",
    "Haryana",
    "Kerala",
    "West Bengal",
    "Madhya Pradesh",
    "Punjab",
    "Odisha",
    "India",
    "Singapore",
    "Dubai",
    "Abu Dhabi",
    "UAE",
    "London",
    "United Kingdom",
    "UK",
    "New York",
    "San Francisco",
    "Austin",
    "Seattle",
    "Boston",
    "Chicago",
    "Los Angeles",
    "Dallas",
    "United States",
    "USA",
    "Toronto",
    "Vancouver",
    "Canada",
    "Berlin",
    "Munich",
    "Germany",
    "Amsterdam",
    "Netherlands",
    "Paris",
    "France",
    "Sydney",
    "Melbourne",
    "Australia",
    "Tokyo",
    "Japan",
    "Remote",
    "APAC",
    "EMEA",
)

_NAME_STOPWORDS = {
    "a", "an", "the", "i", "we", "our", "you", "your", "he", "she", "they",
    "this", "that", "here", "there", "currently", "based", "located", "writing",
    "calling", "reaching", "looking", "interested", "hoping", "seeking",
    "evaluating", "exploring", "working", "happy", "glad", "excited", "pleased",
    "trying", "wanting", "planning", "managing", "leading", "running", "building",
    "email", "lead", "hi", "hello", "dear", "thanks", "thank", "regards",
    "best", "warm", "sincerely", "cheers", "team", "sales", "support",
    "company", "name", "location", "budget", "timeline", "role", "title",
    "designation", "authority", "size", "not", "yes", "no", "maybe", "sure",
    "just", "very", "also", "still", "already", "urgent", "urgently", "asap",
    "new", "small", "medium", "large", "enterprise", "startup", "product",
    "project", "business", "customer", "client", "vendor", "solution",
    "platform", "software", "system", "tool", "service", "demo", "pricing",
    "india", "usa", "uk", "uae", "singapore", "dubai",
}

_COMPANY_STOPWORDS = {
    "i", "we", "our", "you", "your", "the", "a", "an", "this", "that", "my",
    "me", "us", "they", "their", "them", "it", "its", "here", "there", "today",
    "tomorrow", "now", "monday", "tuesday", "wednesday", "thursday", "friday",
    "saturday", "sunday", "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december", "q1", "q2",
    "q3", "q4", "asap", "budget", "timeline", "pricing", "demo", "sales",
    "marketing", "engineering", "finance", "procurement", "operations", "hr",
    "india", "usa", "uk", "uae", "bengaluru", "bangalore", "mumbai", "pune",
    "delhi", "hyderabad", "chennai", "kolkata", "gurugram", "gurgaon", "noida",
    "ahmedabad", "jaipur", "kochi", "singapore", "dubai", "london", "remote",
    "your team", "our team", "my team", "the team", "your company", "our company",
    "your product", "your platform", "a solution", "an enterprise", "this quarter",
    "next quarter", "next month", "this month", "next year", "my manager",
    "our leadership", "the board", "not specified", "unknown", "none", "n/a",
    "high", "medium", "moderate", "low", "immediate", "urgent",
}

_COMPANY_SUFFIX_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9&'.-]*(?:\s+(?:[A-Z][A-Za-z0-9&'.-]*|&|and|of)){0,4}\s+"
    r"(?:Pvt\.?\s*Ltd\.?|Private\s+Limited|Limited|Ltd\.?|LLP|LLC|Inc\.?|Corp\.?|"
    r"Corporation|Technologies|Tech|Solutions|Systems|Services|Analytics|"
    r"Consulting|Group|Enterprises|Industries|Labs|Digital|Software|Infotech|"
    r"Healthcare|Logistics|Retail|Fintech|Media|Ventures|Holdings|Motors|"
    r"Pharma|Bank|Financial|Networks|Robotics|Automation|Cloud|Studio|Studios|"
    r"Works|Partners|Associates))\b"
)

_EXEC_TITLES_RE = re.compile(
    r"\b(?:Chief\s+(?:Executive|Technology|Financial|Operating|Information|Marketing|Revenue|Product|Security|Data|People|HR)\s+Officer|"
    r"CEO|CTO|CFO|COO|CIO|CMO|CRO|CPO|CISO|CHRO|CXO|"
    r"Co[-\s]?Founder|Founder|Managing\s+Director|Executive\s+Director|"
    r"Managing\s+Partner|Owner|President)\b",
    re.IGNORECASE,
)

_SENIOR_TITLES_RE = re.compile(
    r"\b(?:(?:Senior|Executive|Assistant)?\s*Vice\s+President(?:\s+of\s+[A-Za-z&/\s]{2,25})?|"
    r"SVP|EVP|AVP|VP(?:\s*[-,]\s*[A-Za-z&/\s]{2,25}|\s+of\s+[A-Za-z&/\s]{2,25})?|"
    r"(?:Senior\s+)?Director(?:\s+of\s+[A-Za-z&/\s]{2,25})?|"
    r"Head\s+of\s+[A-Za-z&/\s]{2,25}|"
    r"(?:IT|Sales|Marketing|Operations|Finance|Procurement|Product|Engineering|HR|Growth|Revenue|Digital|Data|Security)\s+Head|"
    r"General\s+Manager)\b",
    re.IGNORECASE,
)

_MANAGER_TITLES_RE = re.compile(
    r"\b(?:(?:Senior|Sr\.?|Regional|National|Global|Lead|IT|Sales|Marketing|Operations|Finance|Procurement|Product|Engineering|HR|Project|Program|Business|Account|Solutions|Delivery|Technical)\s+Manager|"
    r"Manager(?:\s+of\s+[A-Za-z&/\s]{2,25})?|"
    r"(?:Tech|Team|Product|Engineering|Solutions|QA|Data)\s+Lead|"
    r"(?:Principal|Senior|Solutions|Enterprise|Cloud)\s+Architect|"
    r"System(?:s)?\s+Administrator|IT\s+Admin(?:istrator)?)\b",
    re.IGNORECASE,
)

_IC_TITLES_RE = re.compile(
    r"\b(?:(?:Senior|Junior|Associate|Software|Backend|Frontend|Full[-\s]?Stack|Data|Business|Sales|Marketing|HR|Operations|Financial|Research|Support|Account|Procurement)\s+"
    r"(?:Engineer|Developer|Analyst|Consultant|Specialist|Coordinator|Executive|Associate|Representative|Officer)|"
    r"Intern|Trainee|Student|Researcher|Freelancer)\b",
    re.IGNORECASE,
)

_REQUIREMENT_SCOPE_TERMS: tuple[tuple[str, str], ...] = (
    (r"\bautomate|\bautomation\b", "workflow automation"),
    (r"\blead\s+(?:qualification|scoring|routing|management|tracking)\b", "lead qualification/management"),
    (r"\bcrm\b", "CRM integration"),
    (r"\berp\b", "ERP integration"),
    (r"\bapi\b|\bwebhook", "API/webhook integration"),
    (r"\bdashboard|\breporting\b|\banalytics\b|\bbi\b", "analytics and reporting"),
    (r"\bonboarding\b", "customer/team onboarding"),
    (r"\bsupport\b|\bticketing\b|\bhelpdesk\b", "support operations"),
    (r"\bbilling\b|\binvoic(?:e|ing)\b|\bpayments?\b", "billing/invoicing"),
    (r"\binventory\b|\bsupply\s+chain\b|\blogistics\b", "inventory/supply chain"),
    (r"\bcompliance\b|\baudit\b|\bsoc\s*2\b|\bgdpr\b|\bhipaa\b|\biso\s*27001\b", "compliance/security"),
    (r"\bsso\b|\bsaml\b|\brbac\b|\brole[-\s]based\b", "enterprise access control"),
    (r"\bmulti[-\s]?(?:location|branch|team|tenant|region)\b", "multi-team rollout"),
    (r"\bmigrat(?:e|ion)\b|\breplac(?:e|ing)\b", "legacy replacement/migration"),
    (r"\bintegrat(?:e|ion|ions)\b", "system integration"),
    (r"\bemail\b|\bwhatsapp\b|\bslack\b|\bteams\b|\bsms\b", "channel integration"),
    (r"\bworkflow|\bpipeline|\bapproval|\bprocess\b", "process orchestration"),
    (r"\bforecast|\brevenue\b|\bpipeline\s+visibility\b", "revenue/pipeline visibility"),
    (r"\bhr\b|\brecruit(?:ing|ment)\b|\bhiring\b|\bresume\b", "HR/recruiting workflows"),
    (r"\bdocument|\bpdf\b|\bsummariz", "document processing"),
)

_PAIN_IMPACT_RE = re.compile(
    r"\b(?:manual(?:ly)?|bottleneck|delay(?:s|ed)?|losing\s+(?:leads|deals|customers|revenue|time)|"
    r"missed\s+(?:leads|deals|sla|opportunities)|slow|inefficient|error[-\s]prone|fragmented|"
    r"disconnected|legacy|outdated|pain\s+point|struggl(?:e|ing)|challenge(?:s)?|"
    r"urgent(?:ly)?|critical|high\s+priority|scaling\s+fast|rapid\s+growth|save\s+\d+|"
    r"reduce\s+(?:cost|time|manual|effort|churn|errors?)|improve\s+(?:conversion|efficiency|speed|accuracy)|"
    r"\d+\s*%\s*(?:increase|decrease|reduction|faster|improvement|growth)|"
    r"\d+\s*\+?\s*(?:hours?|hrs?)\s*(?:/|per|a)\s*(?:day|week|month)|"
    r"thousands?\s+of\s+(?:leads|tickets|requests|documents|records))\b",
    re.IGNORECASE,
)

_CURRENCY_MULTIPLIERS: dict[str, float] = {
    "crore": 10_000_000.0,
    "crores": 10_000_000.0,
    "cr": 10_000_000.0,
    "cr.": 10_000_000.0,
    "lakh": 100_000.0,
    "lakhs": 100_000.0,
    "lac": 100_000.0,
    "lacs": 100_000.0,
    "l": 100_000.0,
    "billion": 1_000_000_000.0,
    "bn": 1_000_000_000.0,
    "million": 1_000_000.0,
    "mn": 1_000_000.0,
    "m": 1_000_000.0,
    "thousand": 1_000.0,
    "k": 1_000.0,
}

_INR_UNIT_RE = re.compile(
    r"(?:crores?|cr\.?|lakhs?|lacs?)", re.IGNORECASE
)

_NO_BUDGET_RE = re.compile(
    r"\b(?:no\s+budget(?:\s+(?:yet|allocated|approved|available|right\s+now))?|"
    r"zero\s+budget|not\s+(?:yet\s+)?budgeted|budget\s+(?:is\s+)?(?:not\s+(?:allocated|approved|decided|finalized|finalised|set|known|defined)|tbd|unknown|n/?a|none)|"
    r"free\s+(?:plan|tier|version|tool|only)|cannot\s+pay|can't\s+pay|unpaid)\b",
    re.IGNORECASE,
)

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def resolve_scoring_config(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge and validate optional scoring configuration overrides."""
    config = copy.deepcopy(DEFAULT_SCORING_CONFIG)
    if not overrides:
        return config
    if not isinstance(overrides, dict):
        raise ValueError("Scoring configuration must be an object.")

    for section in ("weights", "classification_thresholds", "budget_thresholds_inr", "fx_to_inr"):
        if section in overrides:
            if not isinstance(overrides[section], dict):
                raise ValueError(f"Scoring config '{section}' must be an object.")
            config[section].update(overrides[section])

    weights = config["weights"]
    for key in ("budget", "authority", "need", "timeline"):
        val = weights.get(key)
        if not isinstance(val, (int, float)) or val < 0:
            raise ValueError(f"Scoring weight '{key}' must be a non-negative number.")
    total_weight = sum(weights[key] for key in ("budget", "authority", "need", "timeline"))
    if abs(total_weight - 100) > 1e-6:
        raise ValueError(f"Scoring weights must sum to 100 (got {total_weight}).")

    thresholds = config["classification_thresholds"]
    hot_min = thresholds.get("hot_min")
    warm_min = thresholds.get("warm_min")
    if (
        not isinstance(hot_min, (int, float))
        or not isinstance(warm_min, (int, float))
        or not (0 <= warm_min < hot_min <= 100)
    ):
        raise ValueError("Classification thresholds must satisfy 0 <= warm_min < hot_min <= 100.")

    bt = config["budget_thresholds_inr"]
    if not all(isinstance(bt.get(k), (int, float)) and bt[k] > 0 for k in ("minimal", "low", "medium", "high")):
        raise ValueError("Budget thresholds must be positive numbers.")
    if not (bt["minimal"] <= bt["low"] <= bt["medium"] <= bt["high"]):
        raise ValueError("Budget thresholds must be ascending: minimal <= low <= medium <= high.")

    for code, rate in config["fx_to_inr"].items():
        if not isinstance(rate, (int, float)) or rate <= 0:
            raise ValueError(f"FX rate for '{code}' must be a positive number.")

    return config


def qualify_lead(lead_input: Any, scoring_config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Deterministically extract lead fields and score using the rule-based BANT methodology."""
    config = resolve_scoring_config(scoring_config)
    text = _normalize_input(lead_input)
    kv = _parse_key_values(text)

    customer_name = _extract_customer_name(text, kv)
    designation = _extract_designation(text, kv, customer_name)
    company_name = _extract_company_name(text, kv, customer_name, designation)
    location = _extract_location(text, kv)
    company_size, employee_count = _extract_company_size(text, kv)
    budget_details = _extract_budget(text, kv, config["fx_to_inr"])
    timeline_text, timeline_days, timeline_bucket = _extract_timeline(text, kv)
    authority_label, authority_info = _extract_authority(text, kv, designation)
    requirements_text, requirements_list = _extract_requirements(text, kv)
    interest_level = _extract_interest_level(text, kv, timeline_bucket, budget_details)

    customer = {
        "customer_name": customer_name,
        "company_name": company_name,
        "location": location,
        "designation": designation,
        "company_size": company_size,
        "budget": budget_details["display"] if budget_details else None,
        "purchase_timeline": timeline_text,
        "decision_making_authority": authority_label,
        "business_requirements": requirements_text,
        "interest_level": interest_level,
    }

    weights = config["weights"]
    budget_score = _score_budget(budget_details, weights["budget"], config["budget_thresholds_inr"])
    authority_score = _score_authority(authority_info, weights["authority"])
    need_score = _score_need(text, requirements_text, requirements_list, weights["need"])
    timeline_score = _score_timeline(timeline_text, timeline_days, timeline_bucket, weights["timeline"])

    scoring_breakdown = {
        "budget": budget_score,
        "authority": authority_score,
        "need": need_score,
        "timeline": timeline_score,
    }
    total_score = int(
        round(
            budget_score["score"]
            + authority_score["score"]
            + need_score["score"]
            + timeline_score["score"]
        )
    )
    total_score = max(0, min(100, total_score))

    hot_min = config["classification_thresholds"]["hot_min"]
    warm_min = config["classification_thresholds"]["warm_min"]
    if total_score >= hot_min:
        classification = "Hot"
        classification_reason = (
            f"Total score {total_score}/100 meets the Hot threshold (>= {hot_min}), "
            "indicating strong BANT alignment for immediate sales engagement."
        )
    elif total_score >= warm_min:
        classification = "Warm"
        classification_reason = (
            f"Total score {total_score}/100 falls in the Warm range ({warm_min}–{hot_min - 1}), "
            "showing promising fit with one or more dimensions needing qualification."
        )
    else:
        classification = "Cold"
        classification_reason = (
            f"Total score {total_score}/100 is in the Cold range (0–{warm_min - 1}), "
            "reflecting limited buying signals, low readiness, or insufficient information."
        )

    missing_fields = _build_missing_fields(customer, budget_details)
    extracted_count = len(_REQUIRED_CUSTOMER_FIELDS) - len(missing_fields)
    data_completeness = {
        "extracted": extracted_count,
        "total": len(_REQUIRED_CUSTOMER_FIELDS),
        "percentage": round(extracted_count / len(_REQUIRED_CUSTOMER_FIELDS) * 100),
    }

    recommended_actions = _build_recommended_actions(
        classification, customer, scoring_breakdown, missing_fields, budget_details, authority_info, timeline_bucket
    )
    follow_up_email = _build_follow_up_email(
        classification, customer, requirements_list, missing_fields, budget_details, timeline_bucket
    )

    return {
        "type": "lead_qualification",
        "engine": "rule_based",
        "method": "Rule-based BANT extraction and deterministic scoring",
        "ai_generated": False,
        "lead_score": total_score,
        "max_score": 100,
        "classification": classification,
        "classification_reason": classification_reason,
        "customer": customer,
        "company_size_employees": employee_count,
        "budget_details": budget_details,
        "scoring_breakdown": scoring_breakdown,
        "scoring_config": {
            "weights": config["weights"],
            "classification_thresholds": config["classification_thresholds"],
            "budget_thresholds_inr": config["budget_thresholds_inr"],
        },
        "missing_fields": missing_fields,
        "data_completeness": data_completeness,
        "recommended_actions": recommended_actions,
        "follow_up_email": follow_up_email,
        "notice": (
            "Rule-based deterministic lead qualification using the BANT methodology. "
            "This result is NOT AI-generated. Missing details are explicitly reported "
            "rather than inferred. Follow-up email drafts are not sent automatically."
        ),
    }


def _normalize_input(lead_input: Any) -> str:
    if isinstance(lead_input, str):
        return lead_input.replace("\r\n", "\n").replace("\r", "\n").strip()
    if isinstance(lead_input, dict):
        lines = []
        for key, value in lead_input.items():
            if value is None or str(value).strip() == "":
                continue
            label = str(key).replace("_", " ").strip()
            lines.append(f"{label}: {value}")
        return "\n".join(lines)
    if lead_input is None:
        return ""
    return str(lead_input).strip()


def _parse_key_values(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    alias_lookup: dict[str, str] = {}
    for canonical, aliases in _FIELD_ALIASES.items():
        for alias in aliases:
            alias_lookup[alias] = canonical

    for raw_line in text.splitlines():
        line = re.sub(r"^\s*[-*•]\s*", "", raw_line).strip()
        if not line or ":" not in line:
            continue
        match = re.match(r"^([A-Za-z][A-Za-z0-9 /\-]{1,36}?)\s*:\s*(.+)$", line)
        if not match:
            continue
        key = re.sub(r"\s+", " ", match.group(1).strip().lower())
        val = match.group(2).strip()
        if not val or val.lower() in {"n/a", "na", "none", "null", "-", "tbd", "unknown", "not specified"}:
            continue
        canonical = alias_lookup.get(key)
        if canonical and canonical not in parsed:
            parsed[canonical] = val
    return parsed


def _clean_value(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", value).strip(" \t\n.,;:|-–—")
    if not cleaned or cleaned.lower() in {"none", "null", "n/a", "na", "unknown", "not specified", "not provided", "tbd", "-"}:
        return None
    return cleaned


def _extract_customer_name(text: str, kv: dict[str, str]) -> str | None:
    if "customer_name" in kv:
        val = kv["customer_name"]
        # Handle "email@company.com" gracefully: don't treat pure email as name
        if "@" in val:
            local = val.split("<")[0].strip() if "<" in val else ""
            val = local
        # Strip trailing title/company separated by comma or dash ("Priya Nair, VP Sales at X")
        val = re.split(r"\s*(?:,|–|—|\s-\s|\|)\s*", val, maxsplit=1)[0]
        cleaned = _clean_value(val)
        if cleaned and _is_plausible_name(cleaned):
            return cleaned

    patterns = (
        r"\b(?:I am|I'm|My name is|This is)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b",
        r"\b(?:from|lead|prospect|contact|spoke with|met with|reached out from)\s+([A-Z][a-z]+\s+[A-Z][a-z]+)\b",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            candidate = _clean_value(match.group(1))
            if candidate and _is_plausible_name(candidate):
                return candidate

    signoff_match = re.search(
        r"(?:Warm\s+regards|Best\s+regards|Kind\s+regards|Thanks\s*(?:&|and)\s*regards|"
        r"Regards|Best|Thanks|Thank\s+you|Sincerely|Cheers)[,!\s]*\n\s*"
        r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b",
        text,
        re.IGNORECASE,
    )
    if signoff_match:
        candidate = _clean_value(signoff_match.group(1))
        if candidate and _is_plausible_name(candidate):
            return candidate
    return None


def _is_plausible_name(candidate: str) -> bool:
    words = candidate.split()
    if not (1 <= len(words) <= 4):
        return False
    if any(word.lower() in _NAME_STOPWORDS for word in words):
        return False
    if any(char.isdigit() for char in candidate):
        return False
    if any(not re.fullmatch(r"[A-Za-z][A-Za-z'.\-]*", word) for word in words):
        return False
    return True


def _extract_designation(text: str, kv: dict[str, str], customer_name: str | None) -> str | None:
    if "designation" in kv:
        return _clean_value(kv["designation"])

    # Look at line immediately after customer name in sign-off
    if customer_name:
        after_name = re.search(
            rf"{re.escape(customer_name)}\s*(?:,\s*|\n\s*)([^\n,]+)",
            text,
        )
        if after_name:
            snippet = after_name.group(1).strip()
            for pattern in (_EXEC_TITLES_RE, _SENIOR_TITLES_RE, _MANAGER_TITLES_RE, _IC_TITLES_RE):
                found = pattern.search(snippet)
                if found:
                    return _clean_title(found.group(0))

    # Look for explicit title clauses ("as VP of Engineering", "I'm the Head of Operations")
    for pattern in (_EXEC_TITLES_RE, _SENIOR_TITLES_RE, _MANAGER_TITLES_RE, _IC_TITLES_RE):
        found = pattern.search(text)
        if found:
            return _clean_title(found.group(0))
    return None


def _clean_title(raw: str) -> str:
    cleaned = re.split(r"\s+(?:at|with|from|in|for|who|and\s+we|we\s+)\b", raw, maxsplit=1, flags=re.IGNORECASE)[0]
    cleaned = _clean_value(cleaned) or raw.strip()
    return cleaned


def _extract_company_name(
    text: str,
    kv: dict[str, str],
    customer_name: str | None,
    designation: str | None,
) -> str | None:
    if "company_name" in kv:
        return _clean_value(kv["company_name"])

    # 1. Explicit company suffix anywhere (highest precision)
    for match in _COMPANY_SUFFIX_RE.finditer(text):
        candidate = _clean_company(match.group(1))
        if candidate and _is_plausible_company(candidate, customer_name):
            return candidate

    # 2. Preposition patterns ("at Acme Corp", "from BrightPath", "representing Nova Labs")
    prep_patterns = (
        r"\b(?:representing|work(?:ing)?\s+(?:at|for|with)|company(?:\s+name)?(?:\s+is)?)\s+"
        r"([A-Z][A-Za-z0-9&'.-]*(?:\s+(?:[A-Z][A-Za-z0-9&'.-]*|&|and|of)){0,4})",
        r"\b(?:at|from|with)\s+([A-Z][A-Za-z0-9&'.-]*(?:\s+(?:[A-Z][A-Za-z0-9&'.-]*|&|and|of)){0,4})",
    )
    for pattern in prep_patterns:
        for match in re.finditer(pattern, text):
            candidate = _clean_company(match.group(1))
            if candidate and _is_plausible_company(candidate, customer_name):
                if designation and candidate.lower() in designation.lower():
                    continue
                return candidate

    # 3. Sign-off third line (Name \n Designation \n Company)
    if customer_name:
        block = re.search(rf"{re.escape(customer_name)}\n[^\n]+\n([A-Z][A-Za-z0-9&.,'\- ]{{2,50}})", text)
        if block:
            candidate = _clean_company(block.group(1))
            if candidate and _is_plausible_company(candidate, customer_name):
                return candidate

    return None


def _clean_company(raw: str) -> str | None:
    cleaned = re.split(
        r"\s+(?:in|based|located|headquartered|has|have|had|is|are|was|were|we|our|who|with|looking|seeking|needs?|wants?|requires?|about|around|budget|timeline|for\s+a)\b",
        raw,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    cleaned = re.sub(r"[,;:|]+.*$", "", cleaned) if "," in cleaned and not re.search(r",\s*(?:Inc|LLC|Ltd)", cleaned, re.IGNORECASE) else cleaned
    return _clean_value(cleaned)


def _is_plausible_company(candidate: str, customer_name: str | None) -> bool:
    low = candidate.lower().strip()
    if len(low) < 2 or low in _COMPANY_STOPWORDS:
        return False
    if customer_name and low == customer_name.lower():
        return False
    if low in {loc.lower() for loc in _KNOWN_LOCATIONS}:
        return False
    if re.fullmatch(r"[\d\s\-+/.,]+", low):
        return False
    if any(low.startswith(prefix) for prefix in ("hi ", "hello ", "dear ", "regards", "thanks", "budget ", "timeline ")):
        return False
    return True


def _extract_location(text: str, kv: dict[str, str]) -> str | None:
    if "location" in kv:
        return _clean_value(kv["location"])

    # Prefer explicit location phrase first
    known_re = "|".join(re.escape(loc) for loc in sorted(_KNOWN_LOCATIONS, key=len, reverse=True))
    explicit = re.search(
        rf"\b(?:based\s+in|located\s+in|headquartered\s+in|hq\s+(?:in|at)|office(?:s)?\s+in|from)\s+"
        rf"((?:{known_re})(?:\s*,\s*(?:{known_re}))?)\b",
        text,
        re.IGNORECASE,
    )
    if explicit:
        return _clean_value(explicit.group(1))

    # City, Country/State generic pattern
    city_country = re.search(
        r"\b(?:based\s+in|located\s+in|headquartered\s+in|in)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?,\s*[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)\b",
        text,
    )
    if city_country:
        return _clean_value(city_country.group(1))

    # Direct match on known cities/hubs (excluding generic words if standalone lowercase)
    matches: list[str] = []
    for loc in sorted(_KNOWN_LOCATIONS, key=len, reverse=True):
        if loc in {"Remote", "India", "UK", "USA", "UAE"}:
            continue
        found = re.search(rf"(?<![A-Za-z]){re.escape(loc)}(?![A-Za-z])", text, re.IGNORECASE)
        if found:
            matches.append(found.group(0))
            if len(matches) == 2:
                break
    if matches:
        # Check if "India" or country follows
        first = matches[0]
        trailing_country = re.search(
            rf"{re.escape(first)}\s*,\s*(India|United States|USA|United Kingdom|UK|UAE|Singapore|Canada|Germany|Australia)",
            text,
            re.IGNORECASE,
        )
        if trailing_country:
            return _clean_value(f"{first}, {trailing_country.group(1)}")
        return _clean_value(first)

    for country in ("India", "Singapore", "United Kingdom", "United States", "UAE", "USA", "UK", "Remote"):
        if re.search(rf"\b{re.escape(country)}\b", text):
            return country
    return None


def _extract_company_size(text: str, kv: dict[str, str]) -> tuple[str | None, int | None]:
    source = kv.get("company_size", text)
    if "company_size" in kv:
        parsed_num = _parse_employee_count(source)
        return _clean_value(source), parsed_num

    # Range: 200-500 employees / 50 to 100 people
    range_match = re.search(
        r"\b(\d{1,3}(?:,\d{3})+|\d+)\s*(?:-|–|—|to)\s*(\d{1,3}(?:,\d{3})+|\d+)\s*"
        r"(employees?|people|staff|team\s+members?|members?|person(?:nel)?|headcount|users?|seats?|engineers?|sales\s+reps?)\b",
        text,
        re.IGNORECASE,
    )
    if range_match:
        low_num = int(range_match.group(1).replace(",", ""))
        high_num = int(range_match.group(2).replace(",", ""))
        unit = range_match.group(3).lower()
        return f"{low_num:,}–{high_num:,} {unit}", (low_num + high_num) // 2

    # Single count: 350+ employees / ~120 people / 45-person team
    single_match = re.search(
        r"(?:~|approx\.?|approximately|around|about|over|more\s+than|above|nearly|up\s+to)?\s*"
        r"\b(\d{1,3}(?:,\d{3})+|\d+)\s*(\+?)\s*[-\s]?\s*"
        r"(employees?|people|staff|team\s+members?|person(?:nel)?|headcount|full[-\s]time\s+employees?)\b",
        text,
        re.IGNORECASE,
    )
    if single_match:
        num = int(single_match.group(1).replace(",", ""))
        plus = single_match.group(2)
        unit = single_match.group(3).lower()
        return f"{num:,}{plus} {unit}", num

    # Reverse phrasing: "team of 80", "headcount of 1,200", "workforce of 500+"
    reverse_match = re.search(
        r"\b(?:team|company|organization|organisation|workforce|headcount|staff)\s+(?:of|is|size\s*(?:is|of))\s*"
        r"(?:around|about|approx\.?|over|nearly)?\s*(\d{1,3}(?:,\d{3})+|\d+)\s*(\+?)\b",
        text,
        re.IGNORECASE,
    )
    if reverse_match:
        num = int(reverse_match.group(1).replace(",", ""))
        plus = reverse_match.group(2)
        return f"{num:,}{plus} employees", num

    # Qualitative company size descriptors
    qualitative = (
        (r"\bfortune\s*500\b|\blarge\s+enterprise\b|\benterprise[-\s](?:scale|size|sized|organization|organisation|company|firm)\b", "Enterprise", None),
        (r"\bmid[-\s](?:market|size|sized)\s+(?:company|firm|business|organization|organisation|enterprise)\b", "Mid-market", None),
        (r"\b(?:smb|sme|small\s+(?:business|company|team|firm))\b", "Small business (SMB/SME)", None),
        (r"\b(?:early[-\s]stage\s+)?startup\b", "Startup", None),
    )
    for pattern, label, count in qualitative:
        if re.search(pattern, text, re.IGNORECASE):
            return label, count

    return None, None


def _parse_employee_count(text: str) -> int | None:
    nums = [int(n.replace(",", "")) for n in re.findall(r"\d{1,3}(?:,\d{3})+|\d+", text)]
    if not nums:
        return None
    if len(nums) >= 2 and re.search(r"(?:-|–|—|to)", text, re.IGNORECASE):
        return (nums[0] + nums[1]) // 2
    return nums[0]


def _extract_budget(text: str, kv: dict[str, str], fx_to_inr: dict[str, float]) -> dict[str, Any] | None:
    explicit_budget_line = kv.get("budget")
    search_targets = [explicit_budget_line] if explicit_budget_line else []
    search_targets.append(text)

    approval_status = _detect_budget_approval(explicit_budget_line or text)

    for idx, target in enumerate(search_targets):
        if not target:
            continue
        is_kv = idx == 0 and explicit_budget_line is not None
        parsed = _parse_currency_expression(target, fx_to_inr, require_context=not is_kv)
        if parsed:
            parsed["approval_status"] = _detect_budget_approval(target) if approval_status == "unspecified" else approval_status
            return parsed

    no_budget_match = _NO_BUDGET_RE.search(explicit_budget_line or text)
    if no_budget_match:
        return {
            "raw": no_budget_match.group(0).strip(),
            "display": "No budget allocated",
            "currency": None,
            "amount_min": 0.0,
            "amount_max": 0.0,
            "normalized_inr": 0.0,
            "is_range": False,
            "approval_status": "none",
        }

    if explicit_budget_line:
        return {
            "raw": explicit_budget_line,
            "display": explicit_budget_line,
            "currency": None,
            "amount_min": None,
            "amount_max": None,
            "normalized_inr": None,
            "is_range": False,
            "approval_status": approval_status,
        }
    return None


def _detect_budget_approval(text: str) -> str:
    if re.search(r"\b(?:pre[-\s]?approved|approved|sanctioned|allocated|earmarked|signed\s+off|committed|ready\s+to\s+(?:spend|invest|fund))\b", text, re.IGNORECASE):
        return "approved"
    if re.search(r"\b(?:no\s+budget|zero\s+budget|not\s+(?:yet\s+)?(?:allocated|approved|budgeted)|unfunded)\b", text, re.IGNORECASE):
        return "none"
    if re.search(r"\b(?:estimated|tentative|approx\.?|approximately|around|about|rough(?:ly)?|target(?:ing)?|planned|flexible|up\s+to|between|range)\b", text, re.IGNORECASE):
        return "estimated"
    return "unspecified"


def _parse_currency_expression(
    text: str,
    fx_to_inr: dict[str, float],
    require_context: bool = True,
) -> dict[str, Any] | None:
    # Matches Indian or international currency expressions including ranges
    curr_token = r"(?:₹|Rs\.?|INR|rupees?|USD|\$|EUR|€|GBP|£)"
    num_token = r"\d{1,3}(?:,\d{2})+(?:,\d{3})(?:\.\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
    unit_token = r"(?:crores?|cr\.?|lakhs?|lacs?|billions?|bn|millions?|mn|thousands?|k|m|L)"
    # Range: [curr] num [unit] (-|to|and) [curr] num [unit]
    range_re = re.compile(
        rf"(?P<prefix>between\s+|around\s+|approx\.?\s+|up\s+to\s+|over\s+|above\s+|nearly\s+)?"
        rf"(?P<c1>{curr_token})?\s*(?P<n1>{num_token})\s*(?P<u1>{unit_token})?"
        rf"\s*(?:-|–|—|\bto\b|\band\b)\s*"
        rf"(?P<c2>{curr_token})?\s*(?P<n2>{num_token})\s*(?P<u2>{unit_token})?(?![A-Za-z0-9])",
        re.IGNORECASE,
    )
    single_re = re.compile(
        rf"(?P<prefix>around\s+|about\s+|approx\.?\s+|approximately\s+|up\s+to\s+|over\s+|above\s+|nearly\s+|under\s+|below\s+|roughly\s+)?"
        rf"(?P<c1>{curr_token})?\s*(?P<n1>{num_token})\s*(?P<u1>{unit_token})?(?![A-Za-z0-9])",
        re.IGNORECASE,
    )

    best: tuple[int, dict[str, Any]] | None = None

    for match in range_re.finditer(text):
        c1, c2 = match.group("c1"), match.group("c2")
        u1, u2 = match.group("u1"), match.group("u2")
        n1_str, n2_str = match.group("n1"), match.group("n2")
        raw = match.group(0).strip()

        # Skip bare number ranges that look like employee counts, dates, or durations
        trailing = text[match.end():match.end() + 24]
        if not (c1 or c2 or (u1 and _INR_UNIT_RE.fullmatch(u1)) or (u2 and _INR_UNIT_RE.fullmatch(u2))):
            if re.match(r"\s*(?:employees?|people|staff|team|members?|days?|weeks?|months?|years?|hrs?|hours?|minutes?|users?|seats?|%|percent)\b", trailing, re.IGNORECASE):
                continue
        if not (c1 or c2 or u1 or u2):
            continue
        # Lowercase 'm'/'k'/'l' without currency needs budget context & not time/unit words
        if not (c1 or c2) and (u1 or "").lower() in {"l", "m", "k"} and not (u2 and _INR_UNIT_RE.fullmatch(u2)):
            if not _has_budget_context(text, match.start(), match.end()) and require_context:
                continue
        if u1 == "l" or u2 == "l":
            # Only accept uppercase L or currency-prefixed l
            if not (c1 or c2) and not _has_budget_context(text, match.start(), match.end()):
                continue
        if require_context and not (c1 or c2 or (u1 and _INR_UNIT_RE.fullmatch(u1)) or (u2 and _INR_UNIT_RE.fullmatch(u2))):
            if not _has_budget_context(text, match.start(), match.end()):
                continue

        currency = _resolve_currency(c1 or c2, u1 or u2)
        if not currency:
            continue
        # Reject single-letter lowercase unit "m" if followed by meters/minutes/months
        if (u1 or u2) and (u1 or u2).lower() == "m" and not (c1 or c2):
            continue

        unit2 = u2
        unit1 = u1 or (unit2 if unit2 and unit2.lower() in _CURRENCY_MULTIPLIERS else None)
        n1 = _to_number(n1_str) * _multiplier(unit1)
        n2 = _to_number(n2_str) * _multiplier(unit2)
        if n1 <= 0 or n2 <= 0:
            continue
        amount_min, amount_max = (min(n1, n2), max(n1, n2))
        midpoint = (amount_min + amount_max) / 2.0
        normalized_inr = midpoint * fx_to_inr.get(currency, 1.0)
        priority = 3 if (c1 or c2) else 2
        if _has_budget_context(text, match.start(), match.end()):
            priority += 2
        result = {
            "raw": raw,
            "display": _format_budget_display(currency, amount_min, amount_max, True),
            "currency": currency,
            "amount_min": round(amount_min, 2),
            "amount_max": round(amount_max, 2),
            "normalized_inr": round(normalized_inr, 2),
            "is_range": True,
        }
        if best is None or priority > best[0]:
            best = (priority, result)

    if best:
        return best[1]

    for match in single_re.finditer(text):
        c1 = match.group("c1")
        u1 = match.group("u1")
        n1_str = match.group("n1")
        raw = match.group(0).strip()

        if not c1 and not u1:
            if not require_context and _to_number(n1_str) >= 100:
                currency = "INR"
            else:
                continue
        else:
            currency = _resolve_currency(c1, u1)
            if not currency:
                continue

        # Reject "50k" false positives unless currency or budget context
        if u1 and u1.lower() in {"l", "m", "k"}:
            if u1 == "l" and not c1 and not _has_budget_context(text, match.start(), match.end()):
                continue
            if u1.lower() == "m" and not c1 and not _has_budget_context(text, match.start(), match.end()):
                continue
            if u1.lower() == "k" and not c1 and not _has_budget_context(text, match.start(), match.end()):
                continue

        # Reject years (2024–2035) and employee counts
        trailing = text[match.end():match.end() + 24]
        if not c1 and not (u1 and _INR_UNIT_RE.fullmatch(u1)):
            if re.match(r"\s*(?:employees?|people|staff|team|members?|days?|weeks?|months?|years?|hrs?|hours?|minutes?|users?|seats?|%|percent)\b", trailing, re.IGNORECASE):
                continue
        if not c1 and not u1 and 1990 <= _to_number(n1_str) <= 2040:
            continue
        if require_context and not c1 and not (u1 and _INR_UNIT_RE.fullmatch(u1)):
            if not _has_budget_context(text, match.start(), match.end()):
                continue
        if require_context and not c1 and (u1 and _INR_UNIT_RE.fullmatch(u1)):
            # Indian units like "15 lakh" are almost always money, but still check not preceded by "over" population
            pass

        # Extra safety for bare INR numbers without currency symbol or unit: must be in budget context
        val = _to_number(n1_str) * _multiplier(u1)
        if val <= 0:
            continue
        # Handle "₹15" followed by nothing weird vs realistic budget
        normalized_inr = val * fx_to_inr.get(currency, 1.0)
        priority = 3 if c1 else 2
        if _has_budget_context(text, match.start(), match.end()):
            priority += 2
        result = {
            "raw": raw,
            "display": _format_budget_display(currency, val, val, False),
            "currency": currency,
            "amount_min": round(val, 2),
            "amount_max": round(val, 2),
            "normalized_inr": round(normalized_inr, 2),
            "is_range": False,
        }
        if best is None or priority > best[0]:
            best = (priority, result)

    return best[1] if best else None


def _has_budget_context(text: str, start: int, end: int) -> bool:
    window = text[max(0, start - 50):min(len(text), end + 30)]
    return bool(
        re.search(
            r"\b(?:budget|spend|spending|invest|investment|allocat(?:e|ed|ion)|"
            r"approved|sanctioned|earmarked|funding|cost|price|pricing|quote|"
            r"willing\s+to\s+pay|estimate|estimated|annual|contract|deal|acv|arr|inr|rs\.?|rupees?|usd)\b",
            window,
            re.IGNORECASE,
        )
    )


def _resolve_currency(symbol: str | None, unit: str | None) -> str | None:
    if symbol:
        s = symbol.strip().lower().rstrip(".")
        if s in {"₹", "rs", "inr", "rupee", "rupees"}:
            return "INR"
        if s in {"$", "usd"}:
            return "USD"
        if s in {"€", "eur"}:
            return "EUR"
        if s in {"£", "gbp"}:
            return "GBP"
    if unit:
        u = unit.strip().lower().rstrip(".")
        if u in {"lakh", "lakhs", "lac", "lacs", "l", "crore", "crores", "cr"}:
            return "INR"
        if u in {"k", "m", "mn", "million", "bn", "billion", "thousand"}:
            return "INR"
    return None


def _to_number(num_str: str) -> float:
    return float(num_str.replace(",", ""))


def _multiplier(unit: str | None) -> float:
    if not unit:
        return 1.0
    return _CURRENCY_MULTIPLIERS.get(unit.strip().lower(), 1.0)


def _format_budget_display(currency: str, amount_min: float, amount_max: float, is_range: bool) -> str:
    if currency == "INR":
        if is_range and amount_min != amount_max:
            return f"{format_inr(amount_min)}–{format_inr(amount_max)}"
        return format_inr(amount_min)
    symbol = {"USD": "$", "EUR": "€", "GBP": "£"}.get(currency, f"{currency} ")
    if is_range and amount_min != amount_max:
        return f"{_format_intl(symbol, amount_min)}–{_format_intl(symbol, amount_max)}"
    return _format_intl(symbol, amount_min)


def format_inr(amount: float) -> str:
    if amount >= 10_000_000:
        val = amount / 10_000_000
        return f"₹{val:.2f}".rstrip("0").rstrip(".") + " Cr"
    if amount >= 100_000:
        val = amount / 100_000
        return f"₹{val:.2f}".rstrip("0").rstrip(".") + " lakh"
    return f"₹{_format_indian_commas(int(round(amount)))}"


def _format_indian_commas(number: int) -> str:
    s = str(abs(number))
    if len(s) <= 3:
        return f"-{s}" if number < 0 else s
    last_three = s[-3:]
    rest = s[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    formatted = ",".join(reversed(groups)) + "," + last_three
    return f"-{formatted}" if number < 0 else formatted


def _format_intl(symbol: str, amount: float) -> str:
    if amount >= 1_000_000:
        val = amount / 1_000_000
        return f"{symbol}{val:.2f}".rstrip("0").rstrip(".") + "M"
    if amount >= 1_000:
        return f"{symbol}{int(round(amount)):,}"
    return f"{symbol}{amount:,.2f}".rstrip("0").rstrip(".")


def _extract_timeline(text: str, kv: dict[str, str]) -> tuple[str | None, int | None, str]:
    target = kv.get("purchase_timeline") or text
    candidates = [target] if target == text else [target, text]

    for source in candidates:
        low = source.lower()
        # Immediate patterns (0–30 days)
        imm = re.search(
            r"\b(?:asap|immediately|right\s+away|urgent(?:ly)?|this\s+week|next\s+week|"
            r"within\s+(?:the\s+next\s+)?(?:a\s+few\s+days|1\s+week|2\s+weeks?|two\s+weeks?|\d+\s+days?|1\s+month|one\s+month|30\s+days?)|"
            r"by\s+end\s+of\s+(?:this\s+)?month|this\s+month|in\s+(?:a\s+)?(?:week|two\s+weeks|15\s+days|30\s+days))\b",
            source,
            re.IGNORECASE,
        )
        if imm:
            phrase = _clean_value(imm.group(0))
            day_match = re.search(r"(\d+)\s+days?", phrase or "", re.IGNORECASE)
            if day_match and int(day_match.group(1)) > 30:
                days = int(day_match.group(1))
                return _clean_value(target if target in kv.values() else phrase), days, _bucket_for_days(days)
            if day_match:
                return _clean_value(target if source == kv.get("purchase_timeline") else phrase), int(day_match.group(1)), "immediate"
            return _clean_value(target if source == kv.get("purchase_timeline") else phrase), 14, "immediate"

        # Numeric duration: "within 2-3 months", "in 6 weeks", "over the next 6 months"
        dur = re.search(
            r"\b(?:within|in|over\s+the\s+next|next|target(?:ing)?)\s+(?:about\s+|around\s+|the\s+next\s+)?"
            r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?\s*(days?|weeks?|months?|quarters?|years?)\b",
            source,
            re.IGNORECASE,
        )
        if dur:
            n1 = int(dur.group(1))
            n2 = int(dur.group(2)) if dur.group(2) else n1
            avg = (n1 + n2) / 2.0
            unit = dur.group(3).lower()
            if unit.startswith("day"):
                days = int(round(avg))
            elif unit.startswith("week"):
                days = int(round(avg * 7))
            elif unit.startswith("month"):
                days = int(round(avg * 30))
            elif unit.startswith("quarter"):
                days = int(round(avg * 90))
            else:
                days = int(round(avg * 365))
            label = kv.get("purchase_timeline") if source == kv.get("purchase_timeline") else dur.group(0)
            return _clean_value(label), days, _bucket_for_days(days)

        # Quarters / halves / named relative windows
        if re.search(r"\b(?:this\s+quarter|current\s+quarter|end\s+of\s+quarter|next\s+month|within\s+a\s+quarter)\b", low):
            label = kv.get("purchase_timeline") or re.search(
                r"\b(?:this\s+quarter|current\s+quarter|end\s+of\s+quarter|next\s+month|within\s+a\s+quarter)\b",
                source, re.IGNORECASE,
            ).group(0)
            return _clean_value(label), 60, "short_term"

        quarter_match = re.search(r"\b(next\s+quarter|Q[1-4](?:\s*(?:FY\s*)?\d{2,4})?)\b", source, re.IGNORECASE)
        if quarter_match:
            label = kv.get("purchase_timeline") or quarter_match.group(0)
            return _clean_value(label), 120, "mid_term"

        if re.search(r"\b(?:next\s+year|next\s+fiscal|next\s+fy|long[-\s]term|12\+?\s*months?|over\s+a\s+year|later\s+next\s+year|someday|maybe\s+next\s+year)\b", low):
            phrase = kv.get("purchase_timeline") or re.search(
                r"\b(?:next\s+year|next\s+fiscal|next\s+fy|long[-\s]term|12\+?\s*months?|over\s+a\s+year|later\s+next\s+year|someday|maybe\s+next\s+year)\b",
                source, re.IGNORECASE,
            ).group(0)
            return _clean_value(phrase), 365, "long_term"

        if re.search(r"\b(?:no\s+(?:immediate\s+)?(?:timeline|rush|urgency|deadline)|not\s+in\s+a\s+hurry|just\s+(?:browsing|exploring)\s+for\s+(?:the\s+)?future|undecided|flexible\s+timeline)\b", low):
            phrase = kv.get("purchase_timeline") or re.search(
                r"\b(?:no\s+(?:immediate\s+)?(?:timeline|rush|urgency|deadline)|not\s+in\s+a\s+hurry|just\s+(?:browsing|exploring)\s+for\s+(?:the\s+)?future|undecided|flexible\s+timeline)\b",
                source, re.IGNORECASE,
            ).group(0)
            return _clean_value(phrase), None, "vague"

        # Specific month mention ("by March 2027", "in February")
        month_match = re.search(
            r"\b(?:by|in|before|starting)\s+(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)(?:\s+(\d{4}))?\b",
            source,
            re.IGNORECASE,
        )
        if month_match:
            label = kv.get("purchase_timeline") or month_match.group(0)
            return _clean_value(label), 90, "short_term"

    if "purchase_timeline" in kv:
        return _clean_value(kv["purchase_timeline"]), None, "vague"
    return None, None, "unspecified"


def _bucket_for_days(days: int) -> str:
    if days <= 30:
        return "immediate"
    if days <= 90:
        return "short_term"
    if days <= 180:
        return "mid_term"
    return "long_term"


def _extract_authority(
    text: str,
    kv: dict[str, str],
    designation: str | None,
) -> tuple[str | None, dict[str, Any]]:
    explicit = kv.get("decision_making_authority")
    combined = f"{explicit}\n{text}" if explicit else text

    # Check explicit negated/low authority phrases first
    negated_match = re.search(
        r"\b(?:not\s+(?:the\s+)?(?:final\s+|sole\s+)?decision\s+maker|no\s+(?:buying|purchasing|decision|approval)\s+authority|"
        r"need(?:s)?\s+(?:approval|sign[-\s]?off)\s+from\s+(?:my\s+)?(?:manager|boss|director|vp|ceo|cfo|leadership|board|management)|"
        r"must\s+get\s+(?:approval|sign[-\s]?off)\s+from|"
        r"reporting\s+back\s+to|pass(?:ing)?\s+(?:this|it|options)\s+along\s+to|"
        r"just\s+(?:researching|gathering\s+info|checking)\s+for\s+(?:my\s+)?(?:manager|boss|team|company)|"
        r"my\s+(?:manager|boss|director|vp|cfo|ceo)\s+(?:will\s+)?(?:decide|approve))\b",
        combined,
        re.IGNORECASE,
    )

    final_dm_match = re.search(
        r"\b(?:final\s+decision\s+maker|sole\s+decision\s+maker|primary\s+decision\s+maker|"
        r"decision\s+maker|economic\s+buyer|authority\s+to\s+(?:sign|approve|buy|purchase)|"
        r"signing\s+authority|can\s+sign\s+(?:the\s+)?(?:contract|po|order)|"
        r"i\s+(?:make|own)\s+the\s+(?:final\s+)?decision|ready\s+to\s+sign|"
        r"full\s+authority|approved\s+to\s+purchase|i\s+can\s+approve)\b",
        combined,
        re.IGNORECASE,
    )

    if final_dm_match and not negated_match:
        return "Final Decision Maker", {
            "level": "decision_maker",
            "ratio": 1.0,
            "evidence": _clean_value(final_dm_match.group(0)),
            "detail": "Explicit decision-making or contract-signing authority stated.",
        }

    # Executive titles confer top authority unless explicitly negated
    if designation and _EXEC_TITLES_RE.search(designation):
        if negated_match:
            return "Executive (requires additional approval)", {
                "level": "influencer_senior",
                "ratio": 0.72,
                "evidence": f"{designation}; {negated_match.group(0)}",
                "detail": "Executive title detected, though additional approval is mentioned.",
            }
        return "Final Decision Maker", {
            "level": "decision_maker",
            "ratio": 1.0,
            "evidence": designation,
            "detail": f"Executive designation ({designation}) indicates final buying authority.",
        }

    # Senior VP / Director / Head
    if designation and _SENIOR_TITLES_RE.search(designation):
        if negated_match:
            return "Key Evaluator (needs executive approval)", {
                "level": "evaluator",
                "ratio": 0.56,
                "evidence": f"{designation}; {negated_match.group(0)}",
                "detail": "Senior leadership role detected, but final approval rests elsewhere.",
            }
        return "Senior Stakeholder / Budget Owner", {
            "level": "senior_stakeholder",
            "ratio": 0.80,
            "evidence": designation,
            "detail": f"Senior designation ({designation}) typically owns budget or departmental buying decisions.",
        }

    if re.search(r"\b(?:buying\s+committee|decision\s+committee|co[-\s]?decision\s+maker|budget\s+owner|stakeholder)\b", combined, re.IGNORECASE):
        match = re.search(r"\b(?:buying\s+committee|decision\s+committee|co[-\s]?decision\s+maker|budget\s+owner|stakeholder)\b", combined, re.IGNORECASE)
        return "Senior Stakeholder / Buying Committee", {
            "level": "senior_stakeholder",
            "ratio": 0.80,
            "evidence": _clean_value(match.group(0)),
            "detail": "Lead indicated participation in the buying committee or budget ownership.",
        }

    # Manager / Lead / Architect
    if designation and _MANAGER_TITLES_RE.search(designation):
        if negated_match:
            return "Influencer / Evaluator", {
                "level": "influencer",
                "ratio": 0.36,
                "evidence": f"{designation}; {negated_match.group(0)}",
                "detail": "Manager/lead role detected, but final sign-off requires higher-level approval.",
            }
        return "Key Evaluator / Manager", {
            "level": "evaluator",
            "ratio": 0.56,
            "evidence": designation,
            "detail": f"Role ({designation}) typically leads evaluation and recommends solutions to leadership.",
        }

    if re.search(r"\b(?:recommending|leading\s+the\s+evaluation|evaluating\s+(?:vendors|solutions|tools)|shortlisting)\b", combined, re.IGNORECASE) and not negated_match:
        match = re.search(r"\b(?:recommending|leading\s+the\s+evaluation|evaluating\s+(?:vendors|solutions|tools)|shortlisting)\b", combined, re.IGNORECASE)
        return "Key Evaluator", {
            "level": "evaluator",
            "ratio": 0.52,
            "evidence": _clean_value(match.group(0)),
            "detail": "Lead is actively evaluating or shortlisting solutions, without stated final sign-off.",
        }

    if negated_match:
        return "Influencer / No Final Authority", {
            "level": "influencer",
            "ratio": 0.28,
            "evidence": _clean_value(negated_match.group(0)),
            "detail": "Message explicitly notes the contact is not the final decision maker or requires approval.",
        }

    if designation and _IC_TITLES_RE.search(designation):
        return "Influencer / Researcher", {
            "level": "influencer",
            "ratio": 0.28,
            "evidence": designation,
            "detail": f"Role ({designation}) typically influences or researches options rather than signing contracts.",
        }

    if explicit:
        return _clean_value(explicit), {
            "level": "unknown_stated",
            "ratio": 0.36,
            "evidence": _clean_value(explicit),
            "detail": "Authority field was provided but does not match a known high-authority tier.",
        }

    return None, {
        "level": "unspecified",
        "ratio": 0.0,
        "evidence": None,
        "detail": "No designation or decision-making authority information was provided.",
    }


def _extract_requirements(text: str, kv: dict[str, str]) -> tuple[str | None, list[str]]:
    if "business_requirements" in kv:
        raw = _clean_value(kv["business_requirements"])
        items = [part.strip(" •-*") for part in re.split(r"[;\n]+|,(?=\s+[A-Za-z])", raw or "") if part.strip(" •-*")]
        return raw, items or ([raw] if raw else [])

    # Extract sentences containing requirement/need language
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    matched_sentences: list[str] = []
    need_cue_re = re.compile(
        r"\b(?:we\s+(?:need|want|require|are\s+looking|are\s+seeking|would\s+like\s+to)|"
        r"looking\s+(?:for|to)|seeking\s+(?:a|an|to)|trying\s+to|goal\s+is|"
        r"objective\s+is|pain\s+point|challenge(?:s)?\s+(?:is|are)|struggling\s+with|"
        r"require(?:s|ments?)?|must\s+have|automate|replace|migrate|integrate|streamline|"
        r"improve|reduce\s+(?:manual|time|cost|errors))\b",
        re.IGNORECASE,
    )
    for sentence in sentences:
        if len(sentence) < 12:
            continue
        if need_cue_re.search(sentence):
            # Avoid picking up greeting/sign-off lines
            if re.match(r"^(?:hi|hello|dear|thanks|thank you|regards|best)\b", sentence, re.IGNORECASE):
                continue
            matched_sentences.append(sentence)

    if matched_sentences:
        combined = " ".join(matched_sentences[:3])
        return _truncate_clean(combined, 420), matched_sentences[:4]

    # Fall back to specific capability terms if clearly referenced
    scopes = [label for pattern, label in _REQUIREMENT_SCOPE_TERMS if re.search(pattern, text, re.IGNORECASE)]
    if scopes:
        deduped = list(dict.fromkeys(scopes))[:5]
        return ", ".join(deduped).capitalize(), deduped

    return None, []


def _truncate_clean(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(".,;:") + "…"


def _extract_interest_level(
    text: str,
    kv: dict[str, str],
    timeline_bucket: str,
    budget_details: dict[str, Any] | None,
) -> str | None:
    if "interest_level" in kv:
        val = kv["interest_level"].strip().lower()
        if any(word in val for word in ("very high", "high", "strong", "urgent", "hot", "ready", "eager")):
            return "High"
        if any(word in val for word in ("moderate", "medium", "warm", "fair", "evaluating", "considering")):
            return "Moderate"
        if any(word in val for word in ("low", "weak", "cold", "casual", "minimal", "none", "not interested")):
            return "Low"
        return _clean_value(kv["interest_level"])

    if re.search(
        r"\b(?:not\s+interested|no\s+interest|not\s+looking\s+to\s+buy|no\s+plans\s+to\s+(?:buy|purchase)|"
        r"just\s+browsing|just\s+checking|academic\s+(?:project|research)|student\s+project|"
        r"unsubscribe|low\s+interest|no\s+immediate\s+need)\b",
        text,
        re.IGNORECASE,
    ):
        return "Low"

    high_signals = len(
        re.findall(
            r"\b(?:schedule\s+a\s+(?:demo|call|meeting)|book\s+a\s+(?:demo|call|meeting)|"
            r"request(?:ing)?\s+a\s+(?:demo|proposal|quote)|send\s+(?:a\s+)?(?:proposal|quote|contract|pricing)|"
            r"ready\s+to\s+(?:buy|proceed|move\s+forward|sign|start|get\s+started)|"
            r"very\s+interested|highly\s+interested|strong\s+interest|urgent(?:ly)?|asap|"
            r"poc|pilot|trial\s+immediately|move\s+forward)\b",
            text,
            re.IGNORECASE,
        )
    )
    if high_signals >= 1 or (timeline_bucket == "immediate" and budget_details and (budget_details.get("normalized_inr") or 0) > 0):
        return "High"

    moderate_signals = len(
        re.findall(
            r"\b(?:interested|considering|evaluating|comparing|explor(?:e|ing)|learn\s+more|"
            r"share\s+(?:more\s+)?(?:info|details|pricing|brochure|deck)|overview|good\s+fit|"
            r"demo|call|pricing|quote)\b",
            text,
            re.IGNORECASE,
        )
    )
    if moderate_signals >= 1:
        return "Moderate"

    return None


def _score_budget(
    budget_details: dict[str, Any] | None,
    max_score: float,
    thresholds_inr: dict[str, float],
) -> dict[str, Any]:
    if not budget_details:
        return _score_entry(
            label="Budget",
            score=0,
            max_score=max_score,
            status="missing",
            evidence=None,
            reason="No budget amount, range, or spending indicator was found in the lead details.",
        )

    if budget_details.get("approval_status") == "none" or budget_details.get("normalized_inr") == 0:
        return _score_entry(
            label="Budget",
            score=0,
            max_score=max_score,
            status="low",
            evidence=budget_details.get("raw"),
            reason="Lead explicitly indicated no budget is allocated or available.",
        )

    normalized = budget_details.get("normalized_inr")
    if normalized is None:
        return _score_entry(
            label="Budget",
            score=round(max_score * 0.24),
            max_score=max_score,
            status="weak",
            evidence=budget_details.get("display"),
            reason="A budget note was provided, but no parseable currency amount could be verified.",
        )

    if normalized >= thresholds_inr["high"]:
        ratio = 1.0
        status = "strong"
        tier_text = f"meets the high-value tier (>= {format_inr(thresholds_inr['high'])})"
    elif normalized >= thresholds_inr["medium"]:
        ratio = 0.76
        status = "moderate"
        tier_text = f"meets the mid-tier range ({format_inr(thresholds_inr['medium'])}–{format_inr(thresholds_inr['high'])})"
    elif normalized >= thresholds_inr["low"]:
        ratio = 0.48
        status = "weak"
        tier_text = f"falls in the entry tier ({format_inr(thresholds_inr['low'])}–{format_inr(thresholds_inr['medium'])})"
    else:
        ratio = 0.28
        status = "low"
        tier_text = f"is below the standard minimum tier (< {format_inr(thresholds_inr['low'])})"

    score = round(max_score * ratio)
    fx_note = ""
    if budget_details.get("currency") and budget_details["currency"] != "INR":
        fx_note = f" (approx. {format_inr(normalized)} INR equivalent)"
    approval_note = ""
    if budget_details.get("approval_status") == "approved":
        approval_note = " Budget is noted as approved/allocated."
    elif budget_details.get("approval_status") == "estimated":
        approval_note = " Budget is estimated/tentative."

    return _score_entry(
        label="Budget",
        score=score,
        max_score=max_score,
        status=status,
        evidence=budget_details.get("display"),
        reason=f"Budget {budget_details.get('display')}{fx_note} {tier_text}.{approval_note}",
    )


def _score_authority(authority_info: dict[str, Any], max_score: float) -> dict[str, Any]:
    ratio = float(authority_info.get("ratio", 0.0))
    level = authority_info.get("level", "unspecified")
    score = round(max_score * ratio)
    if level == "unspecified":
        status = "missing"
    elif ratio >= 0.8:
        status = "strong"
    elif ratio >= 0.5:
        status = "moderate"
    else:
        status = "weak"
    return _score_entry(
        label="Authority",
        score=score,
        max_score=max_score,
        status=status,
        evidence=authority_info.get("evidence"),
        reason=authority_info.get("detail", "Decision-making authority could not be determined."),
    )


def _score_need(
    text: str,
    requirements_text: str | None,
    requirements_list: list[str],
    max_score: float,
) -> dict[str, Any]:
    if not requirements_text:
        if re.search(r"\b(?:just\s+checking|tell\s+me\s+more|general\s+inquiry|curious|exploring)\b", text, re.IGNORECASE):
            return _score_entry(
                label="Need",
                score=round(max_score * 0.20),
                max_score=max_score,
                status="weak",
                evidence="General inquiry without specific requirements",
                reason="Only general curiosity was expressed; no concrete business requirement or pain point was identified.",
            )
        return _score_entry(
            label="Need",
            score=0,
            max_score=max_score,
            status="missing",
            evidence=None,
            reason="No specific business requirements, challenges, or use cases were stated.",
        )

    matched_scopes = list(dict.fromkeys(
        label for pattern, label in _REQUIREMENT_SCOPE_TERMS if re.search(pattern, f"{requirements_text} {text}", re.IGNORECASE)
    ))
    pain_hits = list(dict.fromkeys(
        m.group(0).strip() for m in _PAIN_IMPACT_RE.finditer(text)
    ))

    # Build proportional score components out of max_score (10 + 7 + 8 = 25 at default weight)
    reasons = []
    raw_points = 0.0

    # Component 1: Explicit requirement description (up to 10/25)
    if len(requirements_text) >= 25 or len(requirements_list) >= 2:
        raw_points += 10.0
        reasons.append("explicit requirements described")
    else:
        raw_points += 6.0
        reasons.append("brief requirement noted")

    # Component 2: Technical/functional scope breadth (up to 7/25)
    if len(matched_scopes) >= 2:
        raw_points += 7.0
        reasons.append(f"concrete scope identified ({', '.join(matched_scopes[:3])})")
    elif len(matched_scopes) == 1:
        raw_points += 4.0
        reasons.append(f"single capability area ({matched_scopes[0]})")

    # Component 3: Pain point, urgency, or measurable impact (up to 8/25)
    if pain_hits:
        raw_points += 8.0
        reasons.append(f"business pain/impact signals ({', '.join(pain_hits[:3])})")

    ratio = min(1.0, raw_points / 25.0)
    score = round(max_score * ratio)
    if ratio >= 0.8:
        status = "strong"
    elif ratio >= 0.5:
        status = "moderate"
    else:
        status = "weak"

    return _score_entry(
        label="Need",
        score=score,
        max_score=max_score,
        status=status,
        evidence=_truncate_clean(requirements_text, 160),
        reason=f"Awarded {score}/{int(max_score)} based on: {'; '.join(reasons)}.",
    )


def _score_timeline(
    timeline_text: str | None,
    timeline_days: int | None,
    timeline_bucket: str,
    max_score: float,
) -> dict[str, Any]:
    if not timeline_text or timeline_bucket == "unspecified":
        return _score_entry(
            label="Timeline",
            score=0,
            max_score=max_score,
            status="missing",
            evidence=None,
            reason="No purchase or implementation timeline was mentioned.",
        )

    ratios = {
        "immediate": (1.0, "strong", "Immediate purchase urgency (within 30 days)."),
        "short_term": (0.80, "strong", "Short-term purchase window (1–3 months)."),
        "mid_term": (0.52, "moderate", "Mid-term evaluation window (3–6 months)."),
        "long_term": (0.24, "weak", "Long-term horizon (6+ months / next year)."),
        "vague": (0.08, "low", "Timeline is non-committal or lacks a clear target window."),
    }
    ratio, status, explanation = ratios.get(timeline_bucket, (0.0, "missing", "Timeline could not be classified."))
    score = round(max_score * ratio)
    day_note = f" (~{timeline_days} days)" if timeline_days is not None else ""
    return _score_entry(
        label="Timeline",
        score=score,
        max_score=max_score,
        status=status,
        evidence=timeline_text,
        reason=f"{explanation} Extracted phrase: '{timeline_text}'{day_note}.",
    )


def _score_entry(
    label: str,
    score: int,
    max_score: float,
    status: str,
    evidence: str | None,
    reason: str,
) -> dict[str, Any]:
    max_int = int(round(max_score))
    pct = round(score / max_score * 100) if max_score > 0 else 0
    return {
        "label": label,
        "score": int(score),
        "max_score": max_int,
        "percentage": max(0, min(100, pct)),
        "status": status,
        "evidence": evidence,
        "reason": reason,
    }


def _build_missing_fields(
    customer: dict[str, Any],
    budget_details: dict[str, Any] | None,
) -> list[dict[str, str]]:
    missing: list[dict[str, str]] = []
    for field_key, label, impact in _REQUIRED_CUSTOMER_FIELDS:
        value = customer.get(field_key)
        if not value:
            missing.append({
                "field": field_key,
                "label": label,
                "impact": impact,
                "reason": f"{label} was not explicitly stated in the lead input.",
            })
        elif field_key == "budget" and budget_details and budget_details.get("normalized_inr") is None:
            missing.append({
                "field": field_key,
                "label": label,
                "impact": impact,
                "reason": "Budget text was provided without a verifiable currency amount.",
            })
    return missing


def _build_recommended_actions(
    classification: str,
    customer: dict[str, Any],
    breakdown: dict[str, dict[str, Any]],
    missing_fields: list[dict[str, str]],
    budget_details: dict[str, Any] | None,
    authority_info: dict[str, Any],
    timeline_bucket: str,
) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    missing_keys = {item["field"] for item in missing_fields}

    if classification == "Hot":
        actions.append({
            "priority": "high",
            "action": "Schedule a tailored solution demo and commercial scoping call.",
            "owner": "Account Executive",
            "timeframe": "Within 24 hours",
            "reason": "Hot lead meets high-priority BANT thresholds and warrants fast-track follow-up.",
        })
        actions.append({
            "priority": "high",
            "action": "Prepare a scoped proposal and implementation roadmap.",
            "owner": "Solutions Engineer",
            "timeframe": "Within 2 business days",
            "reason": "Accelerate conversion while purchase urgency and budget alignment are active.",
        })
    elif classification == "Warm":
        actions.append({
            "priority": "high",
            "action": "Book a 30-minute discovery and qualification call.",
            "owner": "Account Executive",
            "timeframe": "Within 2 business days",
            "reason": "Confirm remaining BANT criteria and move the opportunity toward a demo.",
        })
        actions.append({
            "priority": "medium",
            "action": "Share a relevant case study and ROI summary.",
            "owner": "Sales / SDR",
            "timeframe": "Within 3 business days",
            "reason": "Reinforce business value during the active evaluation phase.",
        })
    else:
        actions.append({
            "priority": "medium",
            "action": "Enroll in a low-touch educational nurture sequence.",
            "owner": "Marketing Nurture",
            "timeframe": "This week",
            "reason": "Keep the brand visible until budget, authority, or timeline matures.",
        })

    # Targeted gap-closure actions
    if "budget" in missing_keys or (budget_details and budget_details.get("approval_status") == "none"):
        actions.append({
            "priority": "high" if classification != "Cold" else "medium",
            "action": "Clarify indicative budget range and funding approval status.",
            "owner": "Account Executive" if classification == "Hot" else "SDR",
            "timeframe": "On next touchpoint",
            "reason": "Budget is missing or unallocated; confirming spend avoids late-stage stalls.",
        })
    if "decision_making_authority" in missing_keys or authority_info.get("ratio", 0) < 0.7:
        actions.append({
            "priority": "high" if classification == "Hot" else "medium",
            "action": "Identify the economic buyer and request an introduction to decision makers.",
            "owner": "Account Executive",
            "timeframe": "Before proposal stage",
            "reason": "Final decision-making authority is unconfirmed or sits above the current contact.",
        })
    if "purchase_timeline" in missing_keys or timeline_bucket in {"vague", "unspecified"}:
        actions.append({
            "priority": "medium",
            "action": "Confirm target go-live date and key evaluation milestones.",
            "owner": "SDR",
            "timeframe": "On next touchpoint",
            "reason": "No concrete purchase timeline was provided to prioritize deal pacing.",
        })
    if "business_requirements" in missing_keys or breakdown["need"]["status"] in {"missing", "weak"}:
        actions.append({
            "priority": "high" if classification != "Cold" else "medium",
            "action": "Run a concise requirements discovery to capture pain points and success metrics.",
            "owner": "Solutions Engineer",
            "timeframe": "Within 3–5 business days",
            "reason": "Business requirements need sharper definition to propose an accurate solution.",
        })
    if "company_size" in missing_keys:
        actions.append({
            "priority": "low",
            "action": "Verify company size and expected user/seat count.",
            "owner": "SDR",
            "timeframe": "During qualification",
            "reason": "Helps align pricing tier and onboarding scope.",
        })

    if customer.get("customer_name") is None:
        actions.append({
            "priority": "low",
            "action": "Confirm primary contact name and designation before outreach.",
            "owner": "SDR",
            "timeframe": "Before sending follow-up",
            "reason": "Personalization details were missing from the submitted lead record.",
        })

    return actions[:6]


def _build_follow_up_email(
    classification: str,
    customer: dict[str, Any],
    requirements_list: list[str],
    missing_fields: list[dict[str, str]],
    budget_details: dict[str, Any] | None,
    timeline_bucket: str,
) -> dict[str, Any]:
    name = customer.get("customer_name")
    first_name = name.split()[0] if name else None
    company = customer.get("company_name")
    designation = customer.get("designation")
    req_summary = customer.get("business_requirements")
    timeline = customer.get("purchase_timeline")
    budget_display = budget_details.get("display") if budget_details and budget_details.get("normalized_inr") else None

    greeting = f"Hi {first_name}," if first_name else "Hi there,"

    if company and requirements_list:
        subject = f"Next steps for {company}'s initiative"
    elif company:
        subject = f"Following up on your inquiry from {company}"
    else:
        subject = "Following up on your inquiry"

    if classification == "Hot":
        subject = f"Fast-tracking your request — {subject}"

    opening = (
        f"Thank you for reaching out from {company}."
        if company
        else "Thank you for getting in touch with us."
    )
    if req_summary:
        opening += f" We noted your focus on: {_truncate_clean(req_summary, 200)}"

    context_bits = []
    if budget_display:
        context_bits.append(f"your indicated budget of {budget_display}")
    if timeline and timeline_bucket != "vague":
        context_bits.append(f"your target timeline ({timeline})")
    if context_bits:
        opening += f" We have also kept {' and '.join(context_bits)} in mind so we can tailor our discussion."

    # Build targeted clarification questions ONLY for missing high-value details
    missing_keys = {item["field"] for item in missing_fields}
    questions = []
    if "business_requirements" in missing_keys:
        questions.append("What are the top 1–2 workflows or business challenges you're hoping to solve?")
    if "budget" in missing_keys:
        questions.append("Do you have an indicative budget range allocated for this project?")
    if "purchase_timeline" in missing_keys:
        questions.append("What target timeline or go-live date are you working toward?")
    if "decision_making_authority" in missing_keys:
        questions.append("Who else on your team should be included in evaluating and approving the solution?")
    if "company_size" in missing_keys and len(questions) < 3:
        questions.append("Roughly how many team members or users would be involved?")

    lines = [greeting, "", opening, ""]

    if classification == "Hot":
        lines.append(
            "Based on the details you shared, this looks like a strong fit. "
            "I would love to set up a focused 30-minute demo and scoping call within the next 24–48 hours "
            "to walk through architecture, pricing, and an implementation plan."
        )
    elif classification == "Warm":
        lines.append(
            "This sounds like a promising fit for your team. "
            "Would you be open to a quick 20–30 minute discovery call this week so we can share relevant examples "
            "and confirm how best to support your goals?"
        )
    else:
        lines.append(
            "I'd be happy to share a brief overview of how similar teams approach this, "
            "with zero pressure until the timing makes sense for you."
        )

    if questions:
        lines.append("")
        lines.append("To make our next conversation as useful as possible, could you briefly share:")
        for question in questions[:3]:
            lines.append(f"- {question}")

    if designation and company:
        signoff_note = f"We look forward to speaking with you and the team at {company}."
    else:
        signoff_note = "Please let me know what works best for you."

    lines.extend(["", signoff_note, "", "Best regards,", "FlowPilot Sales Team"])

    return {
        "to_name": name or "Prospective Customer",
        "subject": subject,
        "body": "\n".join(lines),
        "sent": False,
        "generated_by": "rule_based_template",
    }


CSV_HEADERS: list[str] = [
    "Execution ID",
    "Workflow",
    "Run Date",
    "Lead Score",
    "Max Score",
    "Classification",
    "Budget Score",
    "Authority Score",
    "Need Score",
    "Timeline Score",
    "Customer Name",
    "Company Name",
    "Location",
    "Designation",
    "Company Size",
    "Budget",
    "Normalized Budget (INR)",
    "Purchase Timeline",
    "Decision-Making Authority",
    "Business Requirements",
    "Interest Level",
    "Missing Fields",
    "Data Completeness (%)",
    "Recommended Actions",
    "Follow-up Email Subject",
    "Engine",
]


def _csv_safe(value: Any) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def lead_results_to_csv(records: list[dict[str, Any]]) -> str:
    """Serialize one or more lead qualification execution records into RFC 4180 CSV."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(CSV_HEADERS)

    for rec in records:
        result = rec["result"]
        customer = result.get("customer") or {}
        breakdown = result.get("scoring_breakdown") or {}
        budget_details = result.get("budget_details") or {}
        missing = result.get("missing_fields") or []
        actions = result.get("recommended_actions") or []
        email = result.get("follow_up_email") or {}
        completeness = result.get("data_completeness") or {}

        row = [
            rec.get("execution_id", ""),
            rec.get("workflow_name", ""),
            rec.get("created_at", ""),
            result.get("lead_score", ""),
            result.get("max_score", 100),
            result.get("classification", ""),
            (breakdown.get("budget") or {}).get("score", ""),
            (breakdown.get("authority") or {}).get("score", ""),
            (breakdown.get("need") or {}).get("score", ""),
            (breakdown.get("timeline") or {}).get("score", ""),
            customer.get("customer_name") or "Not specified",
            customer.get("company_name") or "Not specified",
            customer.get("location") or "Not specified",
            customer.get("designation") or "Not specified",
            customer.get("company_size") or "Not specified",
            customer.get("budget") or "Not specified",
            budget_details.get("normalized_inr") if budget_details.get("normalized_inr") is not None else "",
            customer.get("purchase_timeline") or "Not specified",
            customer.get("decision_making_authority") or "Not specified",
            customer.get("business_requirements") or "Not specified",
            customer.get("interest_level") or "Not specified",
            "; ".join(item.get("label", item.get("field", "")) for item in missing),
            completeness.get("percentage", ""),
            " | ".join(item.get("action", "") for item in actions),
            email.get("subject", ""),
            "Rule-based BANT",
        ]
        writer.writerow([_csv_safe(cell) for cell in row])

    return output.getvalue()
