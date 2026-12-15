from functools import lru_cache
import instructor
from openai import OpenAI
from backend.app.config import settings


@lru_cache(maxsize=1)
def get_instructor_client():
    client = OpenAI(
        base_url=settings.OMNIROUTE_BASE_URL,
        api_key=settings.OMNIROUTE_API_KEY or "not-set",
    )
    return instructor.patch(client)
