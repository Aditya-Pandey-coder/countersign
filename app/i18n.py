"""Worker-facing sentences (spoken) in Hindi and Marathi, with an English gloss for judges and employers."""
from datetime import date

MONTHS = {
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "mr": ["जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर"],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
}

T = {
    "welcome": {
        "hi": "नमस्ते! मैं काउंटरसाइन हूँ। मैं आपका हिसाब रखने में मदद करूँगी। पहले एक घर जोड़िए। ऐसे बोलिए: शर्मा मैडम, खाना, तीन हज़ार महीना, दो छुट्टी, ज़्यादा छुट्टी पर सौ रुपये।",
        "mr": "नमस्कार! मी काउंटरसाइन. मी तुमचा हिशोब ठेवायला मदत करेन. आधी एक घर जोडा. असं बोला: शर्मा मॅडम, स्वयंपाक, तीन हजार महिना, दोन सुट्ट्या, जास्त सुट्टीला शंभर रुपये.",
        "en": "Hello! I'm Countersign. I'll help keep your accounts. First add a home. Say: Sharma madam, cooking, 3,000 a month, 2 days off, 100 cut per extra day."},
    "help": {"hi": "मैं आपका हिसाब रखती हूँ। बोलिए कि किस घर से कितना एडवांस मिला, कब छुट्टी ली, या एक्स्ट्रा काम किया। पूरा हफ़्ता एक साथ भी बोल सकती हैं। फिर पूछिए: शर्मा मैडम का हिसाब बताओ, या एडवांस कितना बाकी है। मज़दूरी और हक़ के सवाल भी पूछ सकती हैं।",
             "mr": "मी तुमचा हिशोब ठेवते. सांगा कोणत्या घराकडून किती उचल मिळाली, कधी सुट्टी घेतली, किंवा जास्त काम केलं. पूर्ण आठवडा एकदम सांगू शकता. मग विचारा: शर्मा मॅडमचा हिशोब सांगा, किंवा उचल किती शिल्लक आहे. मजुरी आणि हक्कांबद्दलही विचारू शकता.",
             "en": "I keep your accounts. Tell me which home gave how much advance, when you took leave, or did extra work. You can say the whole week at once. Then ask: tell me Sharma madam's account, or how much advance is left. You can also ask about wages and rights."},
    "link_sent": {"hi": "आपके रिकॉर्ड का लिंक भेज दिया। इसे मालिक या परिवार को दिखा सकती हैं।",
                  "mr": "तुमच्या रेकॉर्डची लिंक पाठवली. ती मालकांना किंवा घरच्यांना दाखवू शकता.",
                  "en": "I've sent the link to your record. You can show it to your employer or family."},
    "multi_head": {"hi": "{n} बातें सुनिए।", "mr": "{n} गोष्टी ऐका.", "en": "{n} things:"},
    "multi_q": {"hi": "सब सही है? कोई गलत हो तो बोलिए, जैसे: दूसरी गलत है, बारह सौ।",
                "mr": "सगळं बरोबर आहे का? काही चुकलं असेल तर सांगा, जसं: दुसरी चूक आहे, बाराशे.",
                "en": "All correct? If one is wrong, say e.g.: the second is wrong, 1,200."},
    "ask_send_multi": {"hi": "इन्हें भेजूँ?", "mr": "हे पाठवू का?", "en": "Send these?"},
    "ask_amount_for": {"hi": "{what} के लिए कितने पैसे? सिर्फ़ रकम बोलिए।", "mr": "{what} साठी किती पैसे? फक्त रक्कम बोला.",
                       "en": "How much for the {what}? Just say the amount."},
    "which_house_for": {"hi": "{what} किस घर की बात है? {list}", "mr": "{what} कोणत्या घराची गोष्ट आहे? {list}",
                        "en": "Which home is the {what} for? {list}"},
    "removed": {"hi": "ठीक है, वह हटा दी।", "mr": "ठीक आहे, ती काढली.", "en": "OK, removed that one."},
    "saved_some_notes": {"hi": "{hh} जुड़ी नहीं हैं, इसलिए वह बात आपकी नोट में है।", "mr": "{hh} जोडलेल्या नाहीत, म्हणून ती गोष्ट तुमच्या नोंदीत आहे.",
                         "en": "{hh} isn't linked, so that one is saved as your note."},
    "confirm_q": {"hi": "सही है?", "mr": "बरोबर आहे का?", "en": "Correct?"},
    "ask_send": {"hi": "{hh} को भेजूँ?", "mr": "{hh} ला पाठवू का?", "en": "Send it to {hh}?"},
    "saved_note": {"hi": "ठीक है, आपकी नोट में सेव हो गया।", "mr": "ठीक आहे, तुमच्या नोंदीत सेव्ह झालं.", "en": "OK, saved as your own note."},
    "sent": {"hi": "{hh} को भेज दिया। जवाब आने पर बताऊँगी।", "mr": "{hh} ला पाठवलं. उत्तर आलं की सांगेन.", "en": "Sent to {hh}. I'll tell you when they reply."},
    "confirmed": {"hi": "{hh} ने पक्का कर दिया: {summary}", "mr": "{hh} ने पक्कं केलं: {summary}", "en": "{hh} confirmed: {summary}"},
    "different": {"hi": "{hh} ने ₹{c} बताया। आपने ₹{a} बोला था। यह एंट्री फ़र्क़ में रखी है। कुछ और याद हो तो बोलिए।",
                  "mr": "{hh} ने ₹{c} सांगितले. तुम्ही ₹{a} सांगितले होते. ही नोंद फरक म्हणून ठेवली आहे. अजून काही आठवत असेल तर बोला.",
                  "en": "{hh} says ₹{c}. You said ₹{a}. This entry is marked Different. Say it if you remember anything else."},
    "different_noamt": {"hi": "{hh} ने यह नहीं माना: {summary} यह एंट्री फ़र्क़ में रखी है।",
                        "mr": "{hh} ने हे मान्य केलं नाही: {summary} ही नोंद फरक म्हणून ठेवली आहे.",
                        "en": "{hh} did not agree: {summary} Marked Different."},
    "ask_amount": {"hi": "कितने पैसे? सिर्फ़ रकम बोलिए।", "mr": "किती पैसे? फक्त रक्कम बोला.", "en": "How much? Just say the amount."},
    "repeat": {"hi": "ठीक है। फिर से पूरा बोलिए।", "mr": "ठीक आहे. पुन्हा पूर्ण बोला.", "en": "OK. Please say it again in full."},
    "not_understood": {"hi": "माफ़ कीजिए, समझ नहीं आया। ऐसे बोलिए: शर्मा मैडम ने पंद्रह सौ एडवांस दिया। या पूछिए: शर्मा मैडम का हिसाब बताओ।",
                       "mr": "माफ करा, समजलं नाही. असं बोला: शर्मा मॅडमनी पंधराशे उचल दिली. किंवा विचारा: शर्मा मॅडमचा हिशोब सांगा.",
                       "en": "Sorry, I didn't understand. Say: Sharma madam gave a 1,500 advance. Or ask: tell me Sharma madam's account."},
    "which_house": {"hi": "कौन सा घर? {list}", "mr": "कोणतं घर? {list}", "en": "Which home? {list}"},
    "no_house": {"hi": "अभी कोई घर नहीं जुड़ा है। ऐसे बोलिए: शर्मा मैडम, तीन हज़ार महीना, दो छुट्टी।",
                 "mr": "अजून कोणतंही घर जोडलेलं नाही. असं बोला: शर्मा मॅडम, तीन हजार महिना, दोन सुट्ट्या.",
                 "en": "No home added yet. Say: Sharma madam, 3,000 a month, 2 days off."},
    "not_linked": {"hi": "आपकी नोट में सेव हो गया। {hh} को जोड़ने के लिए बोलिए: {hh} को जोड़ो।",
                   "mr": "तुमच्या नोंदीत सेव्ह झालं. {hh} ला जोडण्यासाठी बोला: {hh} ला जोडा.",
                   "en": "Saved as your note. To link {hh}, say: link {hh}."},
    "invite": {"hi": "अगला मैसेज {hh} को फ़ॉरवर्ड कीजिए। वे उसे भेजेंगी तो जुड़ जाएँगी।",
               "mr": "पुढचा मेसेज {hh} ला फॉरवर्ड करा. त्यांनी तो पाठवला की त्या जोडल्या जातील.",
               "en": "Forward the next message to {hh}. When they send it, they're linked."},
    "linked": {"hi": "{hh} जुड़ गईं। अब हर एंट्री उनके फ़ोन पर पक्की हो सकती है।",
               "mr": "{hh} जोडल्या गेल्या. आता प्रत्येक नोंद त्यांच्या फोनवर पक्की होऊ शकते.",
               "en": "{hh} is linked. Entries can now be confirmed on their phone."},
    "terms_q": {"hi": "{hh}: ₹{pay} महीना, {leave} छुट्टी, ज़्यादा छुट्टी पर ₹{ded} कटेगा। सही है?",
                "mr": "{hh}: ₹{pay} महिना, {leave} सुट्ट्या, जास्त सुट्टीला ₹{ded} कापले जातील. बरोबर आहे का?",
                "en": "{hh}: ₹{pay}/month, {leave} paid leave days, ₹{ded} per extra day. Correct?"},
    "terms_q_noded": {"hi": "{hh}: ₹{pay} महीना, {leave} छुट्टी। सही है?", "mr": "{hh}: ₹{pay} महिना, {leave} सुट्ट्या. बरोबर आहे का?",
                      "en": "{hh}: ₹{pay}/month, {leave} paid leave days. Correct?"},
    "terms_saved": {"hi": "{hh} जुड़ गया। अब पैसे या छुट्टी की बात बोलिए।", "mr": "{hh} जोडलं. आता पैसे किंवा सुट्टीबद्दल बोला.",
                    "en": "{hh} added. Now tell me about money or leave."},
    "terms_confirmed": {"hi": "{hh} ने आपकी शर्तें पक्की कर दीं।", "mr": "{hh} ने तुमच्या अटी पक्क्या केल्या.", "en": "{hh} confirmed your terms."},
    "terms_different": {"hi": "{hh} ने शर्तें नहीं मानीं। उनसे बात करके फिर से बोलिए।", "mr": "{hh} ने अटी मान्य केल्या नाहीत. त्यांच्याशी बोलून पुन्हा सांगा.",
                        "en": "{hh} did not agree to the terms. Talk to them and record again."},
    "employer_says": {"hi": "{hh} कह रही हैं: {summary} सही है?", "mr": "{hh} सांगत आहेत: {summary} बरोबर आहे का?",
                      "en": "{hh} says: {summary} Correct?"},
    "cs_done": {"hi": "ठीक है, पक्का हो गया।", "mr": "ठीक आहे, पक्कं झालं.", "en": "OK, confirmed."},
    "cs_diff": {"hi": "ठीक है, फ़र्क़ दर्ज कर दिया। {hh} को बता दिया।", "mr": "ठीक आहे, फरक नोंदवला. {hh} ला कळवलं.",
                "en": "OK, recorded as Different. {hh} has been told."},
    "big_amount": {"hi": "ध्यान दीजिए, यह इस घर की महीने की तनख्वाह से ज़्यादा है।", "mr": "लक्ष द्या, हे या घराच्या महिन्याच्या पगारापेक्षा जास्त आहे.",
                   "en": "Note: this is more than this home's monthly pay."},
    "no_terms": {"hi": "{hh} की शर्तें अभी पक्की नहीं हैं, इसलिए कुल रकम नहीं बता सकती।",
                 "mr": "{hh} च्या अटी अजून पक्क्या नाहीत, म्हणून एकूण रक्कम सांगता येत नाही.",
                 "en": "{hh}'s terms aren't confirmed yet, so I can't give a total."},
    "bal_head": {"hi": "{hh} का हिसाब, {month}: तनख्वाह ₹{pay}।", "mr": "{hh} चा हिशोब, {month}: पगार ₹{pay}.", "en": "{hh}, {month}: salary ₹{pay}."},
    "bal_adv": {"hi": "एडवांस कटौती ₹{v}, पक्की।", "mr": "उचल कपात ₹{v}, पक्की.", "en": "Advance repayment ₹{v}, confirmed."},
    "bal_leave": {"hi": "{n} ज़्यादा छुट्टी, ₹{v} कटौती, पक्की।", "mr": "{n} जास्त सुट्टी, ₹{v} कपात, पक्की.", "en": "{n} extra leave day(s), ₹{v} cut, confirmed."},
    "bal_extra": {"hi": "एक्स्ट्रा काम ₹{v}, पक्का।", "mr": "जास्त काम ₹{v}, पक्कं.", "en": "Extra work ₹{v}, confirmed."},
    "bal_ded": {"hi": "दूसरी कटौती ₹{v}, पक्की।", "mr": "इतर कपात ₹{v}, पक्की.", "en": "Other deductions ₹{v}, confirmed."},
    "bal_paid": {"hi": "पहले मिल चुके ₹{v}।", "mr": "आधी मिळालेले ₹{v}.", "en": "Already received ₹{v}."},
    "bal_due": {"hi": "आपको ₹{due} मिलने चाहिए।", "mr": "तुम्हाला ₹{due} मिळायला हवेत.", "en": "You should get ₹{due}."},
    "bal_open": {"hi": "ये बातें {hh} ने पक्की नहीं कीं: {items}। ये पूछ लीजिए।",
                 "mr": "या गोष्टी {hh} ने पक्क्या केल्या नाहीत: {items}. त्या विचारून घ्या.",
                 "en": "Not confirmed by {hh}: {items}. Ask about these."},
    "bal_unagreed_adv": {"hi": "₹{v} एडवांस की कटौती तय नहीं है, इसलिए नहीं जोड़ी।", "mr": "₹{v} उचलीची कपात ठरलेली नाही, म्हणून धरली नाही.",
                         "en": "Repayment for ₹{v} advance was not agreed, so it's not included."},
}

TYPE_WORD = {
    "advance": {"hi": "एडवांस", "mr": "उचल", "en": "advance"},
    "leave": {"hi": "छुट्टी", "mr": "सुट्टी", "en": "leave"},
    "extra_work": {"hi": "एक्स्ट्रा काम", "mr": "जास्त काम", "en": "extra work"},
    "deduction": {"hi": "कटौती", "mr": "कपात", "en": "deduction"},
    "salary_paid": {"hi": "तनख्वाह मिली", "mr": "पगार मिळाला", "en": "salary paid"},
}


ORDINALS = {"hi": ["पहली", "दूसरी", "तीसरी", "चौथी", "पाँचवीं", "छठी"], "mr": ["पहिली", "दुसरी", "तिसरी", "चौथी", "पाचवी", "सहावी"],
            "en": ["First", "Second", "Third", "Fourth", "Fifth", "Sixth"]}


def t(key, lang, **kw):
    lang = lang if lang in ("hi", "mr") else "hi"
    native = T[key][lang].format(**kw)
    en = T[key]["en"].format(**kw)
    return native, en


def money(n):
    if n is None:
        return "?"
    n = int(n)
    s = str(abs(n))
    if len(s) > 3:  # Indian grouping 1,50,000
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:]); head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return ("-" if n < 0 else "") + s


def date_word(d: date, today: date, lang):
    if d == today:
        return {"hi": "आज", "mr": "आज", "en": "today"}[lang]
    if (today - d).days == 1:
        return {"hi": "कल", "mr": "काल", "en": "yesterday"}[lang]
    return f"{d.day} {MONTHS[lang][d.month - 1]}"


def entry_summary(e, hh, lang, today):
    """One sentence describing an entry. e: dict with type, amount, leave_days, event_date, repay_per_month."""
    d = date.fromisoformat(e["event_date"])
    dw = date_word(d, today, lang)
    amt = money(e.get("amount"))
    typ = e["type"]
    if lang == "en":
        if typ == "advance":
            s = f"₹{amt} advance from {hh}, {dw}."
            if e.get("repay_per_month"):
                s += f" ₹{money(e['repay_per_month'])} to be deducted each month."
        elif typ == "leave":
            n = e.get("leave_days") or 1
            s = f"{_n(n)} day(s) leave at {hh}, {dw}."
        elif typ == "extra_work":
            s = f"Extra work at {hh}, {dw}, ₹{amt}."
        elif typ == "deduction":
            s = f"{hh} deducted ₹{amt}, {dw}."
        else:
            s = f"₹{amt} salary received from {hh}, {dw}."
        return s
    if lang == "mr":
        if typ == "advance":
            s = f"{hh} कडून ₹{amt} उचल, {dw}."
            if e.get("repay_per_month"):
                s += f" दर महिन्याला ₹{money(e['repay_per_month'])} कापले जातील."
        elif typ == "leave":
            n = e.get("leave_days") or 1
            s = f"{hh} कडे {dw} {_n(n)} दिवस सुट्टी."
        elif typ == "extra_work":
            s = f"{hh} कडे {dw} जास्त काम, ₹{amt}."
        elif typ == "deduction":
            s = f"{hh} ने {dw} ₹{amt} कापले."
        else:
            s = f"{hh} कडून {dw} ₹{amt} पगार मिळाला."
        return s
    # Hindi
    if typ == "advance":
        s = f"{hh} से ₹{amt} एडवांस, {dw}।"
        if e.get("repay_per_month"):
            s += f" हर महीने ₹{money(e['repay_per_month'])} कटेगा।"
    elif typ == "leave":
        n = e.get("leave_days") or 1
        s = f"{hh} में {dw} {_n(n)} दिन की छुट्टी।"
    elif typ == "extra_work":
        s = f"{hh} में {dw} एक्स्ट्रा काम, ₹{amt}।"
    elif typ == "deduction":
        s = f"{hh} ने {dw} ₹{amt} काटे।"
    else:
        s = f"{hh} से {dw} ₹{amt} तनख्वाह मिली।"
    return s


def employer_summary(e, worker_name, today):
    d = date.fromisoformat(e["event_date"])
    when = f"{d.day} {MONTHS['en'][d.month - 1]}"
    amt = money(e.get("amount"))
    typ = e["type"]
    if typ == "advance":
        s = f"₹{amt} advance on {when}"
        if e.get("repay_per_month"):
            s += f" · to be repaid ₹{money(e['repay_per_month'])}/month"
    elif typ == "leave":
        s = f"{_n(e.get('leave_days') or 1)} day(s) leave on {when}"
    elif typ == "extra_work":
        s = f"Extra work on {when} · ₹{amt}"
    elif typ == "deduction":
        s = f"Deduction of ₹{amt} on {when}"
    else:
        s = f"Salary payment of ₹{amt} on {when}"
    return s


def _n(v):
    v = float(v)
    return str(int(v)) if v.is_integer() else str(v)
