"""Sanity checks for langid.py. Run: python -m pytest test_langid.py  (or python test_langid.py)"""
import json
from pathlib import Path

import langid

HERE = Path(__file__).resolve().parent


def test_prompts_are_detected_as_their_own_language():
    prompts = json.loads((HERE / "prompts.json").read_text(encoding="utf-8"))
    for q in prompts["questions"]:
        for lang in prompts["languages"]:
            got = langid.detect(q[lang])["lang"]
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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
