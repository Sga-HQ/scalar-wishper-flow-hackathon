"""Deterministic shape checks; not proof of truth, identity or jurisdiction."""
import re
import unicodedata
from datetime import date


UNKNOWN = {"unknown", "not known", "don't know", "i don't know", "n/a", "na", "none", "skip", "test", "asdf", "पता नहीं", "मालूम नहीं"}


def digits_to_ascii(text: str) -> str:
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)


def normalise(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def validate(value: str, kind: str, required: bool) -> tuple[str | None, str | None]:
    if not isinstance(value, str):
        return None, "Please provide an answer as text."
    value = normalise(value)
    if not value or value.casefold() in UNKNOWN:
        return (None, "A specific answer is required; ask for clarification.") if required else (None, None)
    if len(value) > 1200 or any(unicodedata.category(c) in {"Cc", "Cs"} for c in value):
        return None, "Answer contains unsupported characters or is too long (maximum 1200 characters)."
    if kind == "name":
        if len(value) > 120 or not any(c.isalpha() for c in value):
            return None, "Please provide a name, including a single name or initials if appropriate."
        if any(not (unicodedata.category(c)[0] in "LM" or c in " .'-’\u200c\u200d") for c in value):
            return None, "Please repeat the name without numbers or unrelated symbols."
    elif kind in {"place", "location"}:
        if not any(c.isalpha() for c in value):
            return None, "Please add a place, street or landmark name rather than only a number."
        if value.casefold() in {"here", "there", "my house", "यहाँ", "वहाँ"}:
            return None, "Please give a street, locality or landmark so the place can be identified."
    elif kind == "pin":
        value = digits_to_ascii(value).replace(" ", "")
        if not re.fullmatch(r"[1-9][0-9]{5}", value):
            return None, "Please provide a six-digit Indian PIN code, or skip it."
    elif kind == "phone":
        value = re.sub(r"[\s()\-]", "", digits_to_ascii(value))
        if value.startswith("+91"):
            value = value[3:]
        if not re.fullmatch(r"[6-9][0-9]{9}", value):
            return None, "Please repeat a ten-digit Indian mobile number, or skip it."
    elif kind == "email":
        if len(value) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            return None, "Please repeat the email address, or skip it."
    elif kind == "date":
        # The model resolves spoken dates only after confirming ambiguous dates.
        try:
            parsed = date.fromisoformat(digits_to_ascii(value))
        except ValueError:
            return None, "Confirm the full date and store it as YYYY-MM-DD."
        value = parsed.isoformat()
    elif kind == "measurement":
        value = digits_to_ascii(value)
        number = re.search(r"\d+(?:\.\d+)?", value)
        if not number or float(number.group()) <= 0 or not any(c.isalpha() for c in value):
            return None, "Please provide a positive area and its unit, such as 100 square metres."
    elif kind == "description":
        if len(value) < 8 or not any(c.isalpha() for c in value):
            return None, "Please explain the issue or request in a short sentence."
    elif not any(c.isalnum() for c in value):
        return None, "Please give a meaningful answer rather than punctuation."
    return value, None
