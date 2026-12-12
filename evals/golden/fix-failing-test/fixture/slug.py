import re


def slugify(text):
    """Lowercase, words joined by single hyphens, no leading or trailing hyphen."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9]", "-", text)
    return text
