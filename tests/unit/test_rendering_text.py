import pytest

from report.rendering.text import to_pdf_safe_text


def as_winansi_text(pdf_text: str) -> str:
    return pdf_text.encode("latin-1").decode("cp1252")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("Sunflower oil 1 L", "Sunflower oil 1 L", id="plain ASCII"),
        pytest.param("a – 5 € café “q” ™", "a – 5 € café “q” ™", id="WinAnsi punctuation and accents"),
        pytest.param("Масло", "?????", id="Cyrillic"),
        pytest.param("tea 🍵", "tea ?", id="astral character as one mark"),
        pytest.param("aĀb", "a?b", id="Latin outside WinAnsi"),
        pytest.param("a\x81b", "a?b", id="code point undefined in WinAnsi"),
        pytest.param("a\x00b\x1bc", "a?b?c", id="control characters"),
        pytest.param("a\nb\tc d", "a b c d", id="whitespace"),
        pytest.param("a\ud800b", "a?b", id="lone surrogate"),
    ],
)
def test_to_pdf_safe_text_should_map_each_character_to_one_winansi_byte_when_text_is_mixed(
    text: str, expected: str
) -> None:
    result = to_pdf_safe_text(text)

    assert as_winansi_text(result) == expected
