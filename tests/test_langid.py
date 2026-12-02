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

