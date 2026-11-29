"""Messy, real-world phrasing. Rules-only (no AI key): this is the worst case the app must still handle."""
import json
from datetime import date, timedelta

import pytest

from app.nlu import parse_entries

TODAY = date(2026, 11, 29)
Y, Y2 = (TODAY - timedelta(days=1)).isoformat(), (TODAY - timedelta(days=2)).isoformat()
HH = [{"id": 1, "label": "शर्मा मैडम", "aliases": json.dumps(["शर्मा", "sharma"])},
      {"id": 2, "label": "कुलकर्णी दीदी", "aliases": json.dumps(["कुलकर्णी", "kulkarni"])}]

# (utterance, [(household, type, amount, repay, date or None)])
SINGLE = [
    ("शर्मा आंटी ने कल डेढ़ हज़ार दिए थे, अगले महीने से पांच सौ काट लेना", [(1, "advance", 1500, 500, Y)]),
    ("Sharma aunty ne kal dedh hazaar diye the, agle mahine se paanch sau kaat lena", [(1, "advance", 1500, 500, Y)]),
    ("sharma madam se 1.5k advance liya", [(1, "advance", 1500, None, None)]),
    ("शर्मा मैडम ने 2000 रुपये एडवांस दिए", [(1, "advance", 2000, None, None)]),
    ("कुलकर्णी दीदी के यहाँ परसों छुट्टी ली", [(2, "leave", None, None, Y2)]),
    ("kulkarni didi ke yahan do din chhutti li", [(2, "leave", None, None, None)]),
    ("शर्मा मैडम ने मेरी तनख्वाह से तीन सौ काट लिए", [(1, "deduction", 300, None, None)]),
    ("शर्मा मैडम से तीन हज़ार तनख्वाह मिली", [(1, "salary_paid", 3000, None, None)]),
    ("शर्मा मैडम के घर मेहमान आए थे, एक्स्ट्रा काम किया, दो सौ देंगी", [(1, "extra_work", 200, None, None)]),
    ("Sharma madam ne 500 advance diya", [(1, "advance", 500, None, None)]),
    ("शर्मा मैडम ने ढाई हज़ार उधार दिए", [(1, "advance", 2500, None, None)]),
    ("शर्मा मॅडमनी काल पाचशे रुपये उचल दिली", [(1, "advance", 500, None, Y)]),
    ("कुलकर्णी ताईंकडे परवा सुट्टी घेतली", [(2, "leave", None, None, Y2)]),
    ("शर्मा मॅडमनी पगारातून दोनशे कापले", [(1, "deduction", 200, None, None)]),
    ("शर्मा मॅडमकडून तीन हजार पगार मिळाला", [(1, "salary_paid", 3000, None, None)]),
    ("शर्मा मैडम ने 12 तारीख को पंद्रह सौ एडवांस दिया", [(1, "advance", 1500, None, "2026-11-12")]),
    ("आज शर्मा मैडम के यहाँ नहीं गई", [(1, "leave", None, None, TODAY.isoformat())]),
    ("sharma madam ne salary 2500 di", [(1, "salary_paid", 2500, None, None)]),
    ("शर्मा मैडम ने एक हज़ार पांच सौ एडवांस दिया, हर महीने ढाई सौ कटेगा", [(1, "advance", 1500, 250, None)]),
    ("Sharma madam ne pandrah sau advance diya har mahine paanch sau katega", [(1, "advance", 1500, 500, None)]),
    ("शर्मा मैडम ने 1,200 रुपये एडवांस दिए", [(1, "advance", 1200, None, None)]),
    ("शर्मा मैडम ने आज 1500 एडवांस दिया है, हर महीना 500 कटेगा।", [(1, "advance", 1500, 500, None)]),
]
MULTI = [
    ("इस हफ्ते शर्मा मैडम के यहाँ दो दिन छुट्टी ली, शर्मा मैडम ने पंद्रह सौ एडवांस दिया और कुलकर्णी दीदी ने दो सौ एक्स्ट्रा काम के दिए",
     [(1, "leave", None, None, None), (1, "advance", 1500, None, None), (2, "extra_work", 200, None, None)]),
    ("Sharma madam ne 1500 advance diya, har mahine 500 katega, aur kal chhutti li",
     [(1, "advance", 1500, 500, None), (1, "leave", None, None, Y)]),
    ("शर्मा मॅडमनी पंधराशे उचल दिली आणि कुलकर्णी ताईंकडे काल सुट्टी घेतली",
     [(1, "advance", 1500, None, None), (2, "leave", None, None, Y)]),
    ("शर्मा मैडम ने 500 एडवांस दिया, और 200 काट भी लिए",
     [(1, "advance", 500, None, None), (1, "deduction", 200, None, None)]),
    ("शर्मा मैडम ने हज़ार रुपये तनख्वाह दी और कुलकर्णी दीदी ने पांच सौ एडवांस दिया",
     [(1, "salary_paid", 1000, None, None), (2, "advance", 500, None, None)]),
    ("कल शर्मा मैडम के यहाँ नहीं गई, परसों कुलकर्णी दीदी के यहाँ भी छुट्टी थी",
     [(1, "leave", None, None, Y), (2, "leave", None, None, Y2)]),
]


def check(text, expected):
    got = parse_entries(text, HH, None, TODAY)
    assert len(got) == len(expected), (text, got)
    for g, (hh, typ, amt, rep, d) in zip(got, expected):
        assert g["household_id"] == hh, (text, g)
        assert g["type"] == typ, (text, g)
        assert g["amount"] == amt, (text, g)
        assert g["repay_per_month"] == rep, (text, g)
        if d:
            assert g["event_date"] == d, (text, g)


@pytest.mark.parametrize("text,expected", SINGLE + MULTI)
def test_messy(text, expected):
    check(text, expected)
