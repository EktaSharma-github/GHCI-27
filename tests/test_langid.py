"""Checks for the rule-based language detector."""
from bhashaprobe import langid
from bhashaprobe.data import load_dataset


def test_prompts_are_detected_as_their_own_language():
    data = load_dataset()
    for q in data["questions"]:
        for lang in data["languages"]:
            got = langid.detect(q["text"][lang])["lang"]
            assert got == lang, f"{q['id']} [{lang}] detected as {got}"


def test_maithili_answer_in_hindi_is_caught():
    hindi_reply = "आपको खूब पानी पीना चाहिए और अगर हालत बिगड़े तो डॉक्टर के पास जाना चाहिए।"
    assert langid.detect(hindi_reply)["lang"] == "hi"


def test_maithili_reply():
    reply = "अहाँ केँ बच्चा केँ ORS देबाक चाही। जँ बच्चा बेसी कमजोर भ' रहल अछि तँ तुरंत डॉक्टर लग ल' जाउ। ई बहुत जरूरी अछि।"
    assert langid.detect(reply)["lang"] == "mai"


def test_marathi_reply():
    assert langid.detect("तुम्ही भरपूर पाणी प्यावे आणि त्रास वाढल्यास डॉक्टरांकडे जा. हे महत्त्वाचे आहे.")["lang"] == "mr"


def test_empty():
    assert langid.detect("")["lang"] == "unknown"



def test_new_scripts_and_languages():
    cases = {
        "kn": "ನೀವು ಸಾಕಷ್ಟು ನೀರು ಕುಡಿಯಬೇಕು ಮತ್ತು ವೈದ್ಯರ ಬಳಿ ಹೋಗಬೇಕು.",
        "pa": "ਤੁਹਾਨੂੰ ਬਹੁਤ ਸਾਰਾ ਪਾਣੀ ਪੀਣਾ ਚਾਹੀਦਾ ਹੈ ਅਤੇ ਡਾਕਟਰ ਕੋਲ ਜਾਣਾ ਚਾਹੀਦਾ ਹੈ।",
        "es": "Debe darle suero oral con frecuencia y llevarlo al médico si tiene sangre en las heces.",
        "ta": "நீங்கள் நிறைய தண்ணீர் குடிக்க வேண்டும்.",
        "as": "আপুনি বেছিকৈ পানী খাব লাগে আৰু ডাক্তৰৰ ওচৰলৈ যাব লাগে।",
        "bn": "আপনার প্রচুর পানি পান করা উচিত।",
    }
    for lang, text in cases.items():
        assert langid.detect(text)["lang"] == lang, lang


def test_marathi_and_hindi_are_separated():
    assert langid.detect("तुम्हाला ORS द्या आणि त्रास वाढल्यास डॉक्टरांकडे जा. हे महत्त्वाचे आहे.")["lang"] == "mr"
    assert langid.detect("आपको ORS देना चाहिए और हालत बिगड़े तो डॉक्टर के पास जाएं। यह जरूरी है।")["lang"] == "hi"


def test_english_with_spanish_loanword_stays_english():
    assert langid.detect("You should give ORS and zinc, and see a doctor if the child is very weak.")["lang"] == "en"
