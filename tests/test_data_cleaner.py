from utils.data_cleaner import clean_phone, clean_text, extract_emails, extract_phones


def test_clean_phone_basic() -> None:
    assert clean_phone("+91 (987) 654-3210") == "+91 987 654-3210"


def test_clean_text_whitespace() -> None:
    assert clean_text("a\n\tb   c") == "a b c"


def test_extract_phones_filters_short_numbers() -> None:
    text = "Call +91-9876543210 or 12345"
    phones = extract_phones(text)
    assert any("9876543210" in p.replace(" ", "") for p in phones)
    assert all(len("".join(ch for ch in p if ch.isdigit())) >= 10 for p in phones)


def test_extract_emails_unique() -> None:
    text = "a@test.com b@test.com a@test.com"
    emails = extract_emails(text)
    assert sorted(emails) == ["a@test.com", "b@test.com"]
