import os
from dotenv import load_dotenv

load_dotenv()

API_ID = int(os.getenv("TG_API_ID", "0"))
API_HASH = os.getenv("TG_API_HASH", "")
PHONE = os.getenv("TG_PHONE", "")

_TARGET_RAW = os.getenv("TG_TARGET_CHANNEL", "").strip()
TARGET_CHANNEL = int(_TARGET_RAW) if _TARGET_RAW.lstrip("-").isdigit() else _TARGET_RAW

_RAW_KW = os.getenv("GROUP_KEYWORDS", "gech,getachew,gecho")
KEYWORDS = [k.strip().lower() for k in _RAW_KW.split(",") if k.strip()]

SESSION_NAME = "monitor"
BACKFILL_MONTHS = int(os.getenv("BACKFILL_MONTHS", "0"))
