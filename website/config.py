import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def get_env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


DATABASE_DIR = BASE_DIR.parent / "DataBase" / "db"
SECRET_KEY = "dev-secret-key-change-before-deployment"
SQLALCHEMY_DATABASE_URI = f"sqlite:///{(DATABASE_DIR / 'Operator_DB.db').as_posix()}"
SQLALCHEMY_BINDS = {"member": f"sqlite:///{(DATABASE_DIR / 'member.db').as_posix()}", }
SQLALCHEMY_TRACK_MODIFICATIONS = False

LLM_API_KEY = get_env("LLM_API_KEY")
LLM_BASE_URL = get_env("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_MODEL = get_env("LLM_MODEL", "gpt-4o-mini")
