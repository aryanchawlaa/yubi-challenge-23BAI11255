import pytest

from voiceguard.normalize import first_amount, normalize
from voiceguard.synth.generator import indian_words


@pytest.mark.parametrize("raw,expected", [
    ("Your outstanding is ₹1,20,000.", "your outstanding is rs 120000 ."),
    ("five thousand two hundred rupees", "5200 rs"),
    ("two hundred and fifty", "250"),
    ("2.5 lakh rupees", "250000 rs"),
    ("nine eight seven six oh five four", "9876054"),   # spelled digits, "oh" inside a run
    ("double five six", "556"),
    ("Oh okay", "oh okay"),                               # "oh" alone is not zero
    ("It is NOT risk-free!", "it is not risk free !"),
    ("I’ve processed it", "i've processed it"),
    ("returns are not, um, guaranteed", "returns are not guaranteed"),  # filler commas removed
    ("Rs. 5000", "rs 5000"),
    ("INR 300", "rs 300"),
])
def test_normalize(raw, expected):
    assert normalize(raw) == expected


@pytest.mark.parametrize("n", [1, 19, 20, 99, 100, 101, 999, 1000, 1001, 99_999, 100_000,
                               1_23_45_678, 10_000_000, 12_34_56_789])
def test_indian_words_roundtrip(n):
    assert normalize(indian_words(n)) == str(n)


@pytest.mark.parametrize("text,amt", [
    ("i have processed your payment of rs 5000", 5000),
    ("we've received 2500 rs", 2500),
    ("payment of 700 is done", 700),
    ("reference number 77312 is done", None),   # bare ids are not amounts
])
def test_first_amount(text, amt):
    assert first_amount(text) == amt
