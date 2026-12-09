import unicodedata

REPLACEMENT_CHARACTER = "?"
WINDOWS_1252 = "cp1252"


def to_pdf_safe_text(text: str) -> str:
    return "".join(_to_pdf_safe_character(character) for character in text)


def _to_pdf_safe_character(character: str) -> str:
    if character.isspace():
        return " "
    if unicodedata.category(character) == "Cc":
        return REPLACEMENT_CHARACTER
    try:
        return chr(character.encode(WINDOWS_1252)[0])
    except UnicodeEncodeError:
        return REPLACEMENT_CHARACTER
