"""Firebase Realtime Database client for CNEST AutoEngage."""
import json
import logging
import os
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

import firebase_admin
from firebase_admin import credentials, db

logger = logging.getLogger(__name__)


class FirebaseClient:
    """All Firebase RTDB operations for CNEST AutoEngage."""

    def __init__(self, database_url: str, service_account_json: str,
                 base_path: str = "cnest-auto-engage"):
        self.base_path = base_path
        self._init_app(database_url, service_account_json)

    # ── Initialization ────────────────────────────────────────────────────────

    def _init_app(self, database_url: str, service_account_json: str):
        if not firebase_admin._apps:
            cred_dict = json.loads(service_account_json)
            cred = credentials.Certificate(cred_dict)
            firebase_admin.initialize_app(cred, {"databaseURL": database_url})
            logger.info("Firebase Admin SDK initialized.")
        else:
            logger.info("Firebase already initialized — reusing existing app.")

    def _ref(self, path: str):
        return db.reference(f"/{self.base_path}/{path}")

    # ── Generic CRUD ─────────────────────────────────────────────────────────

    def get(self, path: str) -> Optional[Any]:
        try:
            return self._ref(path).get()
        except Exception as e:
            logger.error(f"Firebase GET failed [{path}]: {e}")
            return None

    def set(self, path: str, value: Any) -> bool:
        try:
            self._ref(path).set(value)
            return True
        except Exception as e:
            logger.error(f"Firebase SET failed [{path}]: {e}")
            return False

    def update(self, path: str, value: dict) -> bool:
        try:
            self._ref(path).update(value)
            return True
        except Exception as e:
            logger.error(f"Firebase UPDATE failed [{path}]: {e}")
            return False

    def push(self, path: str, value: Any) -> Optional[str]:
        try:
            ref = self._ref(path).push(value)
            return ref.key
        except Exception as e:
            logger.error(f"Firebase PUSH failed [{path}]: {e}")
            return None

    # ── Post Status ───────────────────────────────────────────────────────────

    def get_post_status(self, date_str: str) -> Optional[str]:
        return self.get(f"posts/{date_str}/status")

    def create_post_record(self, date_str: str, data: dict) -> bool:
        data["created_at"] = self._utc_now()
        return self.set(f"posts/{date_str}", data)

    def update_post_status(self, date_str: str, status: str,
                           extra: dict = None) -> bool:
        payload = {"status": status, "updated_at": self._utc_now()}
        if extra:
            payload.update(extra)
        return self.update(f"posts/{date_str}", payload)

    def mark_sent(self, date_str: str, message_id: str) -> bool:
        return self.update_post_status(date_str, "sent", {
            "sent_at": self._utc_now(),
            "whatsapp_message_id": message_id,
        })

    def mark_failed(self, date_str: str, error: str) -> bool:
        return self.update_post_status(date_str, "failed", {
            "error_message": str(error)[:500],
        })

    # ── Settings ──────────────────────────────────────────────────────────────

    def get_settings(self) -> dict:
        defaults = {
            "enabled":           True,
            "auto_send":         True,
            "dry_run":           False,
            "minimum_relevance": 0.70,
            "timezone":          "Asia/Kolkata",
            "posting_time":      "10:00",
            "target_chat_id":    "",
        }
        stored = self.get("settings") or {}
        defaults.update(stored)
        return defaults

    # ── History & Deduplication ───────────────────────────────────────────────

    def get_recent_fingerprints(self, days: int = 30) -> List[str]:
        history = self._ref("history").get() or {}
        if not isinstance(history, dict):
            return []
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
        return [v["fingerprint"] for v in history.values()
                if isinstance(v, dict) and v.get("fingerprint")
                and str(v.get("date") or v.get("recorded_at") or "")[:10] >= cutoff]

    def add_fingerprint(self, fingerprint: str, metadata: dict) -> bool:
        metadata = {**metadata, "fingerprint": fingerprint,
                    "recorded_at": self._utc_now()}
        return self.push("history", metadata) is not None

    # ── Evergreen Topics ──────────────────────────────────────────────────────

    def get_used_evergreen_topics(self) -> List[dict]:
        topics = self.get("evergreen_topics") or {}
        if not isinstance(topics, dict):
            return []
        return list(topics.values())

    def add_evergreen_topic(self, topic: str) -> bool:
        return self.push("evergreen_topics", {
            "topic":   topic,
            "used_at": self._utc_now(),
        }) is not None

    # ── Template Tracking ─────────────────────────────────────────────────────

    def get_last_template(self) -> Optional[str]:
        return self.get("system/last_template")

    def set_last_template(self, template_name: str) -> bool:
        return self.set("system/last_template", template_name)

    # ── System Status ─────────────────────────────────────────────────────────

    def record_success(self) -> bool:
        return self.update("system", {
            "last_success": self._utc_now(),
            "needs_reauthentication": False,
        })

    def record_failure(self, error: str) -> bool:
        return self.update("system", {
            "last_failure": self._utc_now(),
            "last_error":   str(error)[:500],
        })

    def set_needs_reauth(self, value: bool = True) -> bool:
        return self.set("system/needs_reauthentication", value)

    # ── Analytics ─────────────────────────────────────────────────────────────

    def increment_stat(self, stat_name: str) -> bool:
        try:
            ref     = self._ref(f"analytics/{stat_name}")
            current = ref.get() or 0
            ref.set(int(current) + 1)
            return True
        except Exception as e:
            logger.error(f"Stat increment failed [{stat_name}]: {e}")
            return False

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(timezone.utc).isoformat()
