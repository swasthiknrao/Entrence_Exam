import os
import secrets
import string
from datetime import datetime, timezone
from urllib.parse import urlencode

import firebase_admin
from firebase_admin import credentials, firestore
import requests

FIREBASE_WEB_CONFIG = {
    "apiKey": "AIzaSyARwl1JYjk-rd2pgim-8FQnGu1PgBi3Y8Q",
    "authDomain": "exam-fa9b0.firebaseapp.com",
    "projectId": "exam-fa9b0",
    "storageBucket": "exam-fa9b0.firebasestorage.app",
    "messagingSenderId": "169047805650",
    "appId": "1:169047805650:web:5a5382b711b8725af4270b",
    "measurementId": "G-P3CD1TXYTB",
}

_DOC_ID_ALPHABET = string.ascii_letters + string.digits


def _generate_doc_id(length: int = 20) -> str:
    return "".join(secrets.choice(_DOC_ID_ALPHABET) for _ in range(length))


def _encode_firestore_value(value):
    if value is None:
        return {"nullValue": None}
    if value is firestore.SERVER_TIMESTAMP:
        return {"timestampValue": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if isinstance(value, bool):
        return {"booleanValue": value}
    if isinstance(value, int):
        return {"integerValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    if isinstance(value, datetime):
        utc_dt = value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return {"timestampValue": utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")}
    if isinstance(value, dict):
        return {
            "mapValue": {
                "fields": {str(k): _encode_firestore_value(v) for k, v in value.items()}
            }
        }
    if isinstance(value, (list, tuple)):
        return {"arrayValue": {"values": [_encode_firestore_value(v) for v in value]}}
    return {"stringValue": str(value)}


def _decode_firestore_value(raw_value):
    if not isinstance(raw_value, dict):
        return raw_value
    if "nullValue" in raw_value:
        return None
    if "booleanValue" in raw_value:
        return raw_value["booleanValue"]
    if "integerValue" in raw_value:
        return int(raw_value["integerValue"])
    if "doubleValue" in raw_value:
        return float(raw_value["doubleValue"])
    if "timestampValue" in raw_value:
        return raw_value["timestampValue"]
    if "stringValue" in raw_value:
        return raw_value["stringValue"]
    if "mapValue" in raw_value:
        fields = raw_value["mapValue"].get("fields", {})
        return {k: _decode_firestore_value(v) for k, v in fields.items()}
    if "arrayValue" in raw_value:
        values = raw_value["arrayValue"].get("values", [])
        return [_decode_firestore_value(v) for v in values]
    return raw_value


def _decode_document(doc_json):
    name = doc_json.get("name", "")
    doc_id = name.rsplit("/", 1)[-1] if "/" in name else name
    fields = doc_json.get("fields", {})
    data = {k: _decode_firestore_value(v) for k, v in fields.items()}
    return RestDocumentSnapshot(doc_id, data)


def _raise_for_firestore_error(response: requests.Response):
    if response.ok:
        return
    try:
        detail = response.json().get("error", {}).get("message", response.text)
    except ValueError:
        detail = response.text
    if response.status_code == 403:
        raise PermissionError(
            f"Firestore permission denied for project '{FIREBASE_WEB_CONFIG['projectId']}': {detail}. "
            "Place 'serviceAccountKey.json' in the project root or update Firestore security rules."
        )
    raise RuntimeError(f"Firestore REST error ({response.status_code}): {detail}")


class RestDocumentSnapshot:
    """Minimal Firestore DocumentSnapshot-compatible wrapper for REST responses."""

    def __init__(self, doc_id: str, data: dict, exists: bool = True):
        self.id = doc_id
        self._data = data
        self.exists = exists

    def to_dict(self) -> dict:
        return dict(self._data)


class RestDocumentReference:
    """Minimal Firestore DocumentReference-compatible wrapper over the REST API."""

    def __init__(self, client, collection_name: str, doc_id: str):
        self._client = client
        self._collection_name = collection_name
        self.id = doc_id

    @property
    def _url(self) -> str:
        return f"{self._client.base_url}/{self._collection_name}/{self.id}"

    def set(self, data: dict):
        payload = {"fields": {str(k): _encode_firestore_value(v) for k, v in data.items()}}
        response = requests.patch(
            self._url,
            params={"key": self._client.api_key},
            json=payload,
            timeout=15,
        )
        _raise_for_firestore_error(response)
        return response.json()

    def update(self, data: dict):
        payload = {"fields": {str(k): _encode_firestore_value(v) for k, v in data.items()}}
        query = [("key", self._client.api_key)] + [
            ("updateMask.fieldPaths", str(k)) for k in data.keys()
        ]
        url = f"{self._url}?{urlencode(query)}"
        response = requests.patch(url, json=payload, timeout=15)
        _raise_for_firestore_error(response)
        return response.json()

    def get(self):
        response = requests.get(
            self._url,
            params={"key": self._client.api_key},
            timeout=15,
        )
        if response.status_code == 404:
            return RestDocumentSnapshot(self.id, {}, exists=False)
        _raise_for_firestore_error(response)
        return _decode_document(response.json())


    def delete(self):
        response = requests.delete(
            self._url,
            params={"key": self._client.api_key},
            timeout=15,
        )
        if response.status_code == 404:
            return {}
        _raise_for_firestore_error(response)
        return response.json() if response.text else {}


class RestCollectionReference:
    """Minimal Firestore CollectionReference-compatible wrapper over the REST API."""

    def __init__(self, client, collection_name: str):
        self._client = client
        self._collection_name = collection_name

    def document(self, doc_id: str | None = None) -> RestDocumentReference:
        return RestDocumentReference(self._client, self._collection_name, doc_id or _generate_doc_id())

    def get(self) -> list[RestDocumentSnapshot]:
        return list(self.stream())

    def stream(self):
        url = f"{self._client.base_url}/{self._collection_name}"
        params = {"key": self._client.api_key, "pageSize": 300}
        while True:
            response = requests.get(url, params=params, timeout=15)
            _raise_for_firestore_error(response)
            body = response.json()
            for doc_json in body.get("documents", []):
                yield _decode_document(doc_json)
            next_token = body.get("nextPageToken")
            if not next_token:
                break
            params["pageToken"] = next_token


class FirestoreRestClient:
    """Firestore client backed by the Firebase project's REST API and Web API key."""

    def __init__(self, project_id: str, api_key: str):
        self.project_id = project_id
        self.api_key = api_key
        self.base_url = f"https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents"

    def collection(self, name: str) -> RestCollectionReference:
        return RestCollectionReference(self, name)


def _find_service_account_path() -> str | None:
    env_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    candidates = [
        env_path,
        os.path.join(os.getcwd(), "serviceAccountKey.json"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "serviceAccountKey.json"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


DEFAULT_QUIZ_SETTINGS = {
    "exam_enabled": False,
    "show_score": True,
    "senior_passcode": "2626",
}


def get_quiz_settings(db) -> dict:
    """Read shared quiz control toggles from Firestore settings/quiz."""
    settings = dict(DEFAULT_QUIZ_SETTINGS)
    try:
        doc = db.collection("settings").document("quiz").get()
        if getattr(doc, "exists", False):
            data = doc.to_dict() or {}
            if "exam_enabled" in data:
                settings["exam_enabled"] = bool(data["exam_enabled"])
            if "show_score" in data:
                settings["show_score"] = bool(data["show_score"])
            if "senior_passcode" in data and str(data["senior_passcode"]).strip():
                settings["senior_passcode"] = str(data["senior_passcode"]).strip()
    except Exception as exc:
        print(f"Warning reading quiz settings: {exc}")
    return settings


def update_quiz_settings(db, updates: dict) -> dict:
    """Persist shared quiz control toggles to Firestore settings/quiz."""
    current = get_quiz_settings(db)
    for key in ("exam_enabled", "show_score"):
        if key in updates:
            current[key] = bool(updates[key])
    if "senior_passcode" in updates and str(updates["senior_passcode"]).strip():
        current["senior_passcode"] = str(updates["senior_passcode"]).strip()
    current["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.collection("settings").document("quiz").set(current)
    return current


def get_firestore_client():
    """Return a Firestore client for the configured Firebase project.

    Uses FIREBASE_SERVICE_ACCOUNT_JSON or serviceAccountKey.json when available;
    otherwise connects to project 'exam-fa9b0' via the Firestore REST API.
    """
    raw_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON")
    if raw_json:
        import json as _json
        if not firebase_admin._apps:
            cred = credentials.Certificate(_json.loads(raw_json))
            firebase_admin.initialize_app(cred, {"projectId": FIREBASE_WEB_CONFIG["projectId"]})
        return firestore.client()

    cred_path = _find_service_account_path()
    if cred_path:
        if not firebase_admin._apps:
            cred = credentials.Certificate(cred_path)
            firebase_admin.initialize_app(cred, {"projectId": FIREBASE_WEB_CONFIG["projectId"]})
        return firestore.client()

    print(
        f"Warning: 'serviceAccountKey.json' not found. Connecting to Firebase project "
        f"'{FIREBASE_WEB_CONFIG['projectId']}' via Firestore REST API."
    )
    return FirestoreRestClient(
        project_id=FIREBASE_WEB_CONFIG["projectId"],
        api_key=FIREBASE_WEB_CONFIG["apiKey"],
    )
