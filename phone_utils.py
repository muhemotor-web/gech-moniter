import re
import phonenumbers

_PHONE_CANDIDATE = re.compile(
    r"(?:(?:\+|00)\d{1,3}[\s\-\.]?)?(?:\(?\d{1,4}\)?[\s\-\.]?){2,5}\d{2,4}"
)

def extract_phone_numbers(text):
    if not text:
        return []
    found, seen = [], set()
    for m in _PHONE_CANDIDATE.finditer(text):
        raw = m.group(0).strip()
        digits = re.sub(r"\D", "", raw)
        if len(digits) < 9:
            continue
        n = _normalize(raw)
        if n and n not in seen:
            seen.add(n)
            found.append(n)
    return found

def _normalize(raw):
    raw = raw.strip()
    for region in (None, "ET", "US", "GB", "AE", "KE", "NG", "IN"):
        try:
            num = phonenumbers.parse(raw, region)
            if phonenumbers.is_valid_number(num):
                return phonenumbers.format_number(
                    num, phonenumbers.PhoneNumberFormat.E164
                )
        except phonenumbers.NumberParseException:
            continue
    cleaned = re.sub(r"[\s\-\.\(\)]", "", raw)
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    if cleaned.startswith("+") and len(re.sub(r"\D", "", cleaned)) >= 9:
        return cleaned
    return None
