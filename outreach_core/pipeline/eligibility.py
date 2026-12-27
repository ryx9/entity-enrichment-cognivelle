import re

WORLDWIDE = re.compile(
    r"\b(?:worldwide|globally|anywhere in the world|anywhere(?! (?:in|within)\b)|all countries)\b",
    re.I,
)
REGION = re.compile(
    r"\b(?:US|USA|U\.S\.|United States|UK|United Kingdom|EU|Europe(?:an Union)?|EMEA|"
    r"Canada|CAN|LATAM|Latin America|Americas|North America|APAC|Asia Pacific|"
    r"India|Brazil|Poland|Germany|France|Tokyo|Japan|Switzerland|Zurich|"
    r"Australia|New Zealand|Singapore|Pakistan|PK|South Asia|Asia)\b",
    re.I,
)
# Only interpret region abbreviations in location fields or explicitly remote phrases.
REMOTE_ZONE = re.compile(
    r"\bremote\s*(?:\(|[-–—:]\s*|(?:only\s+)?(?:in|within|from)\s+)"
    r"([^)|;.\n]{1,160})", re.I,
)
RESIDENCY = re.compile(
    r"\b(?:must|need to|required to)\s+(?:be (?:based|located)|reside|live)\s+"
    r"(?:in|within)\s+([^).;|\n]{1,100})", re.I,
)
HOURS = re.compile(
    r"\b(?:working hours|business hours|hours|timezone|time zone|overlap|preferred)\b", re.I,
)
COUNTRY_REGIONS = {
    "PK": {"pakistan", "pk", "asia", "asia pacific", "apac", "south asia"},
    "US": {"us", "usa", "u.s", "united states", "north america", "americas"},
    "CA": {"ca", "can", "canada", "north america", "americas"},
    "GB": {"uk", "gb", "united kingdom", "europe", "emea"},
    "IN": {"india", "in", "asia", "asia pacific", "apac", "south asia", "emea"},
}


def location_restriction(role: str, location: str, description: str, country: str) -> str | None:
    accepted = COUNTRY_REGIONS.get(country, {country.lower()})
    headline = f"{role} | {location}"
    regions = [
        part for part in [
            location, *REMOTE_ZONE.findall(f"{headline}\n{description[:2000]}"),
            *RESIDENCY.findall(description[:4000]),
        ]
        if part.strip()
    ]
    for part in regions:
        # Time-zone overlap and preferred locations are softer than residency rules.
        if HOURS.search(part) and not re.search(r"\bonly\b", part, re.I):
            part = re.split(r"[,;]|\bwith\b", part, maxsplit=1, flags=re.I)[0]
            if HOURS.search(part):
                continue
        if WORLDWIDE.search(part):
            excluded = re.split(r"\b(?:except|excluding)\b", part, maxsplit=1, flags=re.I)
            if len(excluded) == 2:
                denied = {match[0].lower().rstrip(".") for match in REGION.finditer(excluded[1])}
                if denied & accepted:
                    return f"The listing explicitly excludes {country}"
            continue
        allowed = {match[0].lower().rstrip(".") for match in REGION.finditer(part)}
        if not allowed:
            continue
        if not allowed & accepted:
            return f"Listed remote locations do not include {country}"
    if re.search(r"\bhybrid\b", headline, re.I) and not (
        WORLDWIDE.search(headline)
        or any(
            {match[0].lower().rstrip(".") for match in REGION.finditer(part)}
            & accepted
            for part in REMOTE_ZONE.findall(headline)
        )
        or re.search(r"\b(?:fully|100\s*%)\s+remote\b", headline, re.I)
    ):
        return "The listing does not establish a fully remote option"
    return None


SENIOR_TITLE = re.compile(
    r"\b(?:senior|sr\.?|principal|head of|director|vice president|vp|chief)\b"
    r"|\b(?:staff|lead)\s+(?:software|full.stack|front.end|back.end|engineer|developer|"
    r"architect|researcher|designer|scientist|product|technical)\b"
    r"|\b(?:staff|lead)\s*(?:$|[,/|)])"
    r"|\b(?:engineering|technical|team|tech|research|design|platform|product) lead\b",
    re.I,
)


USD_PAY = re.compile(
    r"(?<![\w$])(?P<currency>USD\s*\$?|US\$|\$)?\s*"
    r"(?P<low>\d[\d,]*(?:\.\d+)?)\s*(?P<scale>k)?"
    r"(?:\s*(?:[-–—]|to)\s*(?:USD\s*|US)?\$?\s*"
    r"\d[\d,]*(?:\.\d+)?\s*(?P<high_scale>k)?)?"
    r"(?(currency)(?:\s*USD\b)?|\s*USD\b)(?![\w,])", re.I,
)
PAY_CONTEXT = re.compile(
    r"\b(?:salary|salaries|base pay|annual pay|compensation|pay range|per year|annual(?:ly)?|"
    r"USD[/ ](?:yr|year))\b|/\s*(?:yr|year)\b", re.I,
)
NONANNUAL_OR_OTHER_CURRENCY = re.compile(
    r"(?:/\s*(?:h(?:r|our)?|mo(?:nth)?|wk|week)\b|\bper (?:hour|month|week)\b|"
    r"\b(?:hourly|monthly|weekly|CAD|AUD|NZD|SGD|HKD|MXN)\b)", re.I,
)
EXPERIENCE = re.compile(
    r"\b(?P<years>\d{1,2})(?:\s*(?:[-–—]|to)\s*\d{1,2})?\s*\+?\s*"
    r"years?\s+(?:of\s+)?(?:(?:relevant|commercial|industry|professional|work|hands-on|software engineering|software development|engineering)\s+)*experience\b",
    re.I,
)
OPTIONAL = re.compile(r"\b(?:preferred|nice to have|bonus|desirable|a plus|optional|up to)\b", re.I)


def high_salary(role: str, description: str) -> bool:
    for is_title, text in ((True, role), (False, description[:5000])):
        text = re.sub(r"â(?:\x80[\x93\x94]|€[“”])", "–", text)
        for match in USD_PAY.finditer(text):
            before = text[max(0, match.start() - 42):match.start()]
            after = text[match.end():match.end() + 25]
            nearby = f"{before}{match[0]}{after}"
            if re.search(r"\bup to\s*$", before, re.I) or NONANNUAL_OR_OTHER_CURRENCY.search(nearby):
                continue
            if not is_title and not PAY_CONTEXT.search(nearby):
                continue
            amount = float(match["low"].replace(",", ""))
            if match["scale"] or (amount < 1000 and match["high_scale"]):
                amount *= 1000
            if amount >= 100_000:
                return True
    return False


def role_restriction(role: str, early_career: bool, description: str = "") -> str | None:
    if not early_career:
        return None
    if SENIOR_TITLE.search(role):
        return "The title calls for seniority beyond the configured early-career search"
    for match in EXPERIENCE.finditer(description[:5000]):
        nearby = description[max(0, match.start() - 22):match.end() + 25]
        if int(match["years"]) >= 3 and not OPTIONAL.search(nearby):
            return "The listing asks for at least three years of experience"
    if high_salary(role, description):
        return "Advertised annual USD pay starts at 100,000 or more"
    return None
