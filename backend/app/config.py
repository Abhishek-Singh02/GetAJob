import os
import yaml
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings

load_dotenv()

class Settings(BaseSettings):
    OMNIROUTE_BASE_URL: str = os.getenv("OMNIROUTE_BASE_URL", "http://localhost:20128/v1")
    OMNIROUTE_API_KEY: str = os.getenv("OMNIROUTE_API_KEY", "")
    LLM_MODEL_FAST: str = os.getenv("LLM_MODEL_FAST", "")
    LLM_MODEL_SMART: str = os.getenv("LLM_MODEL_SMART", "")
    GMAIL_A_ADDRESS: str = os.getenv("GMAIL_A_ADDRESS", "")
    GMAIL_A_APP_PASSWORD: str = os.getenv("GMAIL_A_APP_PASSWORD", "")
    GMAIL_B_ADDRESS: str = os.getenv("GMAIL_B_ADDRESS", "")
    GMAIL_B_APP_PASSWORD: str = os.getenv("GMAIL_B_APP_PASSWORD", "")
    DRY_RUN: bool = os.getenv("DRY_RUN", "true").lower() == "true"

settings = Settings()

def load_config_yaml():
    config_path = Path(__file__).parent.parent.parent / "config.yaml"
    if not config_path.exists():
        return {}
    with open(config_path, "r") as f:
        return yaml.safe_load(f)

config_yaml = load_config_yaml()
