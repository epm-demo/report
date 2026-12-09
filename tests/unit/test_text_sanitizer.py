import pytest

from report.rendering.text import to_pdf_safe_text


@pytest.mark.parametrize("text", ["Sunflower oil 1 L", "Price: 12.50", ""])
def test_to_pdf_safe_text_should_keep_ascii_when_text_is_plain(text: str) -> None:
    assert to_pdf_safe_text(text) == text


def winansi_bytes_as_text(text: str) -> str:
    return text.encode("latin-1").decode("cp1252")


@pytest.mark.parametrize("text", ["a – b", "5 €", "café", "“q”", "™"])
def test_to_pdf_safe_text_should_keep_winansi_characters_as_winansi_bytes(text: str) -> None:
    result = to_pdf_safe_text(text)

    assert winansi_bytes_as_text(result) == text
    assert len(result) == len(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Масло", "?????"), ("tea 🍵", "tea ?"), ("日本", "??"), ("aĀb", "a?b")],
)
def test_to_pdf_safe_text_should_replace_non_winansi_characters_with_question_mark(text: str, expected: str) -> None:
    assert to_pdf_safe_text(text) == expected


def test_to_pdf_safe_text_should_replace_each_astral_character_with_single_question_mark() -> None:
    assert to_pdf_safe_text("😀😀") == "??"


@pytest.mark.parametrize("character", ["\x81", "\x8d", "\x8f", "\x90", "\x9d"])
def test_to_pdf_safe_text_should_replace_characters_undefined_in_winansi(character: str) -> None:
    assert to_pdf_safe_text(character) == "?"


@pytest.mark.parametrize("character", ["\x00", "\x07", "\x1b", "\x7f"])
def test_to_pdf_safe_text_should_replace_control_characters(character: str) -> None:
    assert to_pdf_safe_text(f"a{character}b") == "a?b"


@pytest.mark.parametrize("whitespace", ["\n", "\t", "\r", " ", " "])
def test_to_pdf_safe_text_should_turn_whitespace_into_space(whitespace: str) -> None:
    assert to_pdf_safe_text(f"a{whitespace}b") == "a b"


def test_to_pdf_safe_text_should_not_raise_on_lone_surrogate() -> None:
    assert to_pdf_safe_text("a\ud800b") == "a?b"


def test_to_pdf_safe_text_should_produce_single_byte_text_when_input_is_mixed() -> None:
    result = to_pdf_safe_text("Масло – 5 € 🍵 日本 \x00 ok")

    assert winansi_bytes_as_text(result) == "????? – 5 € ? ?? ? ok"
