"""الإعدادات من متغيرات البيئة ومن backend/.env (§1، والأقسام التي تستعمل كل إعداد)."""
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BACKEND_DIR / "data" / "fba.db"

Weekday = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class Settings(BaseSettings):
    """كل إعداد، مقروءاً من البيئة ومن backend/.env (البيئة أولاً، والقيم الفارغة تُهمَل).

    أسماء الحقول هي أسماء المتغيرات بأحرف صغيرة: GROQ_API_KEY يصير groq_api_key.
    """
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    groq_api_key: SecretStr | None = None
    jwt_secret: SecretStr | None = None
    jwt_expire_days: int = 7
    cors_origins: str = "http://localhost:5173"  # مفصولة بفواصل
    login_max_failures: int = 5
    login_lock_minutes: int = 5
    invite_days: int = 7
    database_url: str = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    chroma_host: str = "localhost"
    chroma_port: int = 8001
    ollama_base_url: str = "http://localhost:11434"
    embedding_model: str = "bge-m3"
    ollama_keep_alive: str = "60m"  # كم يُبقي Ollama النموذج bge-m3 محمّلاً بعد كل طلب (§1)
    model_main: str = "openai/gpt-oss-120b"
    model_small: str = "openai/gpt-oss-20b"
    agent_model: Literal["main", "small"] = "main"  # النموذج الذي يعمل خلف POST /chat
    reasoning_effort: Literal["low", "medium", "high"] = "low"
    llm_max_steps: int = 6
    llm_max_tokens: int = 800  # أكبر رد قيس كان 533 رمزاً، وحجز أكثر من ذلك لا يطيل الانتظار (§13)
    llm_timeout: float = 30.0
    memory_messages: int = 10  # القيمة 0 تطفئ ذاكرة المحادثة
    memory_hours: int = 24
    memory_max_tokens: int = 600
    tool_mode: Literal["native", "json"] = "native"
    agent_today: date | None = None
    week_start: Weekday = "saturday"
    trend_threshold: float = 0.3
    corrections_enabled: bool = True  # ذاكرة التصحيحات (§6.7)، وبرامج التقييم تطفئها بنفسها
    # مسافة cosine التي يُسترجع تحتها تصحيح سابق (§6.7). كيف اختيرت القيمة: أعدنا تمثيل الاسترجاع كما يحدث في التشغيل
    # على قسم التطوير (dev) من بيانات RQ3، بلا نموذج لغوي، وأخذنا أصغر قيمة توصل أكبر عدد من خطوات العادات إلى تصحيح من
    # عادتها (8 من 12، القرار F2 في الخطوة 9c، وresults/tune_corrections_20261225_192306/). وهي تُدخل أمثلة من عادات
    # أخرى أيضاً، وقد قاس RQ3 أثر ذلك (§13.2).
    corrections_max_distance: float = 0.54
    grounding_repair: bool = True  # محاولة إصلاح واحدة إذا كان في الرد أرقام بلا سند (§6.9)
    seed_manager_password: SecretStr | None = None
    seed_member_password: SecretStr | None = None

    def model_id(self, name: str) -> str:
        """'main' أو 'small' ← معرّف النموذج في Groq (السجل في §6.3)."""
        return {"main": self.model_main, "small": self.model_small}[name]

    @property
    def cors_origin_list(self) -> list[str]:
        """قيمة CORS_ORIGINS مقسومة عند الفواصل، بلا عناصر فارغة."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def groq_key_present(self) -> bool:
        """True إذا كان GROQ_API_KEY مضبوطاً وغير فارغ. لا يُعرض المفتاح نفسه أبداً."""
        return bool(self.groq_api_key and self.groq_api_key.get_secret_value())

    def today(self) -> date:
        """قيمة AGENT_TODAY إن ضُبطت (لتقييم قابل للإعادة، §7.4)، وإلا التاريخ الحقيقي."""
        return self.agent_today or date.today()


@lru_cache
def get_settings() -> Settings:
    """الإعدادات، تُقرأ مرة واحدة لكل عملية (process)."""
    return Settings()
