"""تطبيع النص العربي (normalisation)، تشترك فيه قواعد «اي/لا» (§6.5) والكلمات المفتاحية للفئات في البحث (§7.1).

يكتب الناس الكلمة نفسها بهمزات وتشكيل مختلفين، فتفوتنا الكلمة لو قارنّا النص الخام.
"""
import re
import unicodedata

_HAMZA = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و", "ئ": "ي"})
_PUNCTUATION = re.compile(r"[^\w\s]|_")


def normalise(text: str) -> str:
    """النص بلا تشكيل ولا علامات ترقيم ولا أشكال الهمزة، بأحرف صغيرة وفراغات مفردة."""
    text = "".join(c for c in unicodedata.normalize("NFC", text)
                   if unicodedata.category(c) not in ("Mn", "Cf") and c != "ـ")
    return " ".join(_PUNCTUATION.sub(" ", text.translate(_HAMZA).lower()).split())
