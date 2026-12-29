"""كود التقييم (§2 و§9). يعمل في backend/.venv من جذر المستودع: python -m eval.<module>.

الاستثناء gp1_build.py وgp1_answer.py وgp1_truncation.py: تعمل في بيئة مشروع التخرج 1 (venv الجذر) من داخل
baseline/، ويشغّلها الكود هنا ولا يستوردها أبداً.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "eval"
DATA_DIR = ROOT / "data" / "eval"
GENERATED = DATA_DIR / "generated"
RESULTS = ROOT / "results"
GP1_PYTHON = ROOT / "venv" / "Scripts" / "python.exe"

sys.path.insert(0, str(ROOT / "backend"))  # من أجل `app`، فهي ليست مثبَّتة كحزمة
