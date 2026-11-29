"""Number guard: finds money amounts in Hindi / Marathi / English speech transcripts.

Deterministic on purpose. The AI extractor's amount is only accepted if this module
(or plain digits in the transcript) agree with it.
"""
import re

# ---------- word lists ----------
HI_UNITS = """एक 1|दो 2|तीन 3|चार 4|पांच 5|पाँच 5|छह 6|छः 6|छै 6|सात 7|आठ 8|नौ 9|दस 10|ग्यारह 11|बारह 12|तेरह 13|
चौदह 14|पंद्रह 15|पन्द्रह 15|सोलह 16|सत्रह 17|अठारह 18|उन्नीस 19|बीस 20|इक्कीस 21|बाईस 22|तेईस 23|चौबीस 24|पच्चीस 25|
छब्बीस 26|सत्ताईस 27|अट्ठाईस 28|अठाईस 28|उनतीस 29|तीस 30|इकतीस 31|बत्तीस 32|तैंतीस 33|चौंतीस 34|पैंतीस 35|छत्तीस 36|
सैंतीस 37|अड़तीस 38|उनतालीस 39|चालीस 40|इकतालीस 41|बयालीस 42|तैंतालीस 43|चवालीस 44|पैंतालीस 45|छियालीस 46|सैंतालीस 47|
अड़तालीस 48|उनचास 49|पचास 50|इक्यावन 51|बावन 52|तिरपन 53|चौवन 54|पचपन 55|छप्पन 56|सत्तावन 57|अट्ठावन 58|उनसठ 59|साठ 60|
इकसठ 61|बासठ 62|तिरसठ 63|चौंसठ 64|पैंसठ 65|छियासठ 66|सड़सठ 67|अड़सठ 68|उनहत्तर 69|सत्तर 70|इकहत्तर 71|बहत्तर 72|तिहत्तर 73|
चौहत्तर 74|पचहत्तर 75|छिहत्तर 76|सतहत्तर 77|अठहत्तर 78|उन्यासी 79|अस्सी 80|इक्यासी 81|बयासी 82|तिरासी 83|चौरासी 84|पचासी 85|
छियासी 86|सतासी 87|अट्ठासी 88|नवासी 89|नब्बे 90|इक्यानवे 91|बानवे 92|तिरानवे 93|चौरानवे 94|पचानवे 95|छियानवे 96|सत्तानवे 97|
अट्ठानवे 98|निन्यानवे 99"""

MR_UNITS = """दोन 2|पाच 5|सहा 6|नऊ 9|दहा 10|अकरा 11|बारा 12|तेरा 13|चौदा 14|पंधरा 15|सोळा 16|सतरा 17|अठरा 18|एकोणीस 19|
वीस 20|एकवीस 21|बावीस 22|तेवीस 23|चोवीस 24|पंचवीस 25|सव्वीस 26|सत्तावीस 27|अठ्ठावीस 28|एकोणतीस 29|तीस 30|पस्तीस 35|
चाळीस 40|पंचेचाळीस 45|पन्नास 50|पंचावन्न 55|साठ 60|पासष्ट 65|सत्तर 70|पंचाहत्तर 75|ऐंशी 80|पंच्याऐंशी 85|नव्वद 90|पंचाण्णव 95"""

ROMAN_UNITS = """ek 1|do 2|don 2|teen 3|tin 3|char 4|chaar 4|paanch 5|panch 5|paach 5|pach 5|chhe 6|che 6|chah 6|saha 6|saat 7|sat 7|
aath 8|ath 8|nau 9|nav 9|das 10|daha 10|gyarah 11|gyara 11|barah 12|bara 12|terah 13|tera 13|chaudah 14|chauda 14|pandrah 15|
pandra 15|pandhra 15|solah 16|sola 16|satrah 17|satra 17|atharah 18|athara 18|unnis 19|bees 20|bis 20|vees 20|pachchis 25|pachis 25|
pachees 25|tees 30|tis 30|chalis 40|chaalis 40|pachas 50|pachaas 50|pannas 50|saath 60|sattar 70|assi 80|aenshi 80|nabbe 90|navvad 90|
one 1|two 2|three 3|four 4|five 5|six 6|seven 7|eight 8|nine 9|ten 10|eleven 11|twelve 12|fifteen 15|twenty 20|fifty 50"""

def _parse(block):
    out = {}
    for item in block.replace("\n", "").split("|"):
        item = item.strip()
        if item:
            w, v = item.rsplit(" ", 1)
            out[w] = float(v)
    return out

UNITS = {}
for blk in (HI_UNITS, MR_UNITS, ROMAN_UNITS):
    UNITS.update(_parse(blk))

MULTIPLIERS = {
    "सौ": 100, "शंभर": 100, "sau": 100, "so": 100, "shambhar": 100, "hundred": 100,
    "हज़ार": 1000, "हजार": 1000, "हज़ार": 1000, "hazaar": 1000, "hazar": 1000, "hajar": 1000, "hajaar": 1000, "thousand": 1000, "k": 1000,
    "लाख": 100000, "lakh": 100000, "lac": 100000,
}
# whole-number fractions that act as units
FRACTION_UNITS = {"डेढ़": 1.5, "डेढ": 1.5, "दीड": 1.5, "dedh": 1.5, "deed": 1.5, "did": 1.5,
                  "ढाई": 2.5, "अडीच": 2.5, "dhai": 2.5, "adhai": 2.5, "adich": 2.5}
# prefix modifiers: (kind)
MODIFIERS = {"सवा": "sava", "सव्वा": "sava", "sava": "sava", "savva": "sava",
             "साढ़े": "saade", "साढे": "saade", "साडे": "saade", "saade": "saade", "sade": "saade", "saadhe": "saade",
             "पौने": "paune", "पावणे": "paune", "paune": "paune", "pavne": "paune"}

DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
MR_SHE = re.compile(r"^(.+?)शे$")  # Marathi compounds: पंधराशे = 1500, पाचशे = 500


def normalize(text: str) -> str:
    t = (text or "").translate(DEV_DIGITS).lower()
    t = re.sub(r"(?<=\d),(?=\d)", "", t)          # 1,500 -> 1500
    t = t.replace("₹", " ").replace("rs.", " ").replace("rs", " ")
    t = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", t)          # keep 1.5, drop other dots
    t = re.sub(r"[।,!?;:()\"'\-–/]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _token_value(tok):
    """Return ('unit', v) | ('mult', v) | ('mod', kind) | None"""
    if re.fullmatch(r"\d+(\.\d+)?", tok):
        return ("unit", float(tok))
    m = re.fullmatch(r"(\d+(?:\.\d+)?)k", tok)
    if m:
        return ("unit", float(m.group(1)) * 1000)
    if tok in UNITS:
        return ("unit", UNITS[tok])
    if tok in FRACTION_UNITS:
        return ("unit", FRACTION_UNITS[tok])
    if tok in MULTIPLIERS:
        return ("mult", MULTIPLIERS[tok])
    if tok in MODIFIERS:
        return ("mod", MODIFIERS[tok])
    m = MR_SHE.match(tok)
    if m:
        base = m.group(1)
        if base in UNITS:
            return ("unit", UNITS[base] * 100)
        if base in FRACTION_UNITS:
            return ("unit", FRACTION_UNITS[base] * 100)
    return None


def find_amounts(text: str):
    """All numbers spoken in the text, in order. 'pandrah sau' -> 1500, 'डेढ़ हज़ार' -> 1500."""
    toks = normalize(text).split(" ")
    results, total, current, mod, active = [], 0.0, 0.0, None, False

    def flush():
        nonlocal total, current, mod, active
        if active:
            val = total + current
            if val > 0:
                results.append(int(round(val)) if abs(val - round(val)) < 1e-9 else val)
        total, current, mod, active = 0.0, 0.0, None, False

    for tok in toks:
        tv = _token_value(tok)
        if tv is None:
            flush(); continue
        kind, v = tv
        if kind == "mod":
            if active and current:
                flush()
            mod, active = v, True
            continue
        if kind == "unit":
            if active and current and not mod:
                # two plain numbers in a row ("500 1000") are separate amounts
                flush()
            if mod == "saade":
                v = v + 0.5
            elif mod == "sava":
                v = v + 0.25
            elif mod == "paune":
                v = v - 0.25
            mod = None
            current += v
            active = True
        elif kind == "mult":
            if mod == "sava":       # "सवा सौ" = 125
                current, mod = 1.25, None
            elif mod == "paune":    # "पौने सौ" = 75
                current, mod = 0.75, None
            current = (current or 1) * v
            active = True
            if v >= 1000:
                total += current
                current = 0.0
    flush()
    return results


def amount_candidates(text: str):
    return set(int(a) for a in find_amounts(text) if float(a).is_integer())


def agrees(amount, text) -> bool:
    if amount is None:
        return False
    try:
        a = int(round(float(amount)))
    except (TypeError, ValueError):
        return False
    return a in amount_candidates(text)
