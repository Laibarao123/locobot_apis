"""
Locabot FastAPI Backend — v2.0
================================
All API routes live here.
Whisper (speech-to-text) is used in locabot_reception.py (the robot/camera side).
This server does NOT run Whisper — it only receives results from the robot.

File structure:
  main.py              ← entry point  (python main.py)
  locabot_api.py       ← this file — all FastAPI routes
  locabot_reception.py ← robot side  (camera + whisper + face recognition)

Endpoints:
  POST   /admin/login
  GET    /admin/logout
  GET    /admin/api/visits
  GET    /admin/api/officials
  POST   /admin/api/officials
  DELETE /admin/api/officials/{name}
  POST   /notify
  POST   /respond/{visit_id}
  GET    /poll/{visit_id}
  GET    /visits/{official_name}
  GET    /dashboard/{official_name}
  GET    /
"""

# ─────────────────────────────────────────────────────────────────────────────
#  Imports
# ─────────────────────────────────────────────────────────────────────────────
import os
import re
import json
import uuid
import time
import threading
import importlib.util

from typing import Optional

from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware
from pydantic import BaseModel

# ─────────────────────────────────────────────────────────────────────────────
#  App setup
# ─────────────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Locabot API",
    version="2.0.0",
    description=(
        "Reception management backend. "
        "The robot (locabot_reception.py) uses Whisper locally for speech-to-text "
        "and posts results to this server via /notify."
    ),
)

# Session middleware — for admin cookie-based auth
app.add_middleware(
    SessionMiddleware,
    secret_key="locabot_secret_2024",   # change in production
    session_cookie="locabot_session",
    max_age=3600,                        # session expires in 1 hour
)

# CORS — allow any origin so the dashboard frontend can call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─────────────────────────────────────────────────────────────────────────────
#  Config
# ─────────────────────────────────────────────────────────────────────────────
ADMIN_PASSWORD = "admin123"          # TODO: move to .env in production
OFFICIALS_FILE = "officials.json"    # persistent storage for officials
VISITS_LOCK    = threading.Lock()    # guards the in-memory VISITS dict
OFFICIALS_LOCK = threading.Lock()    # guards the in-memory OFFICIALS dict
VISITS: dict   = {}                  # { visit_id: visit_record }

# ─────────────────────────────────────────────────────────────────────────────
#  Officials — load / save / sync
# ─────────────────────────────────────────────────────────────────────────────

def _load_from_reception() -> dict:
    """
    Try to read STAFF_DIRECTORY from locabot_reception.py.
    Falls back to hardcoded defaults if the file is missing.
    """
    try:
        spec = importlib.util.spec_from_file_location(
            "locabot_reception",
            os.path.join(os.path.dirname(__file__), "locabot_reception.py"),
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return {
            n: {"email": i.get("email", ""), "phone": i.get("phone", "")}
            for n, i in mod.STAFF_DIRECTORY.items()
        }
    except Exception:
        return {
            "Alice Johnson":  {"email": "alice@company.com",  "phone": "+1-555-0101"},
            "Bob Smith":      {"email": "bob@company.com",    "phone": "+1-555-0102"},
            "Carol Williams": {"email": "carol@company.com",  "phone": "+1-555-0103"},
        }


def load_officials() -> dict:
    """Load officials from officials.json, or fall back to reception.py."""
    if os.path.exists(OFFICIALS_FILE):
        with open(OFFICIALS_FILE) as f:
            return json.load(f)
    return _load_from_reception()


def save_officials(officials: dict) -> None:
    """Persist officials to disk and sync back to locabot_reception.py."""
    with open(OFFICIALS_FILE, "w") as f:
        json.dump(officials, f, indent=2)
    _patch_reception_staff(officials)


def _patch_reception_staff(officials: dict) -> None:
    """
    Rewrite the STAFF_DIRECTORY block inside locabot_reception.py
    so the robot always has the latest staff list.
    """
    path = os.path.join(os.path.dirname(__file__), "locabot_reception.py")
    if not os.path.exists(path):
        return
    try:
        with open(path) as f:
            content = f.read()

        lines = ["STAFF_DIRECTORY = {\n"]
        for name, info in officials.items():
            lines.append(
                f'    "{name}": {{"email": "{info["email"]}", "phone": "{info["phone"]}"}},\n'
            )
        lines.append("}")

        new_content = re.sub(
            r"STAFF_DIRECTORY\s*=\s*\{.*?\}",
            "".join(lines),
            content,
            flags=re.DOTALL,
        )
        with open(path, "w") as f:
            f.write(new_content)
        print("[Admin] locabot_reception.py synced.")
    except Exception as e:
        print(f"[Admin] Sync error: {e}")


# Load on startup
OFFICIALS: dict = load_officials()

# ─────────────────────────────────────────────────────────────────────────────
#  Auth dependency
# ─────────────────────────────────────────────────────────────────────────────

def require_admin(request: Request):
    """FastAPI dependency — raises 401 if not logged in as admin."""
    if not request.session.get("admin"):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized. Please login at POST /admin/login"
        )


# ─────────────────────────────────────────────────────────────────────────────
#  Pydantic request schemas
# ─────────────────────────────────────────────────────────────────────────────

class AdminLoginBody(BaseModel):
    password: str


class OfficialBody(BaseModel):
    name: str
    email: str
    phone: Optional[str] = ""
    original_name: Optional[str] = None   # set when editing an existing official


class NotifyBody(BaseModel):
    """
    Posted by locabot_reception.py when a visitor arrives.

    HOW WHISPER IS USED (in locabot_reception.py, NOT here):
    ─────────────────────────────────────────────────────────
    1. Camera detects a face and holds for TRIGGER_TIME seconds.
    2. Robot plays a beep, then records RECORD_SECONDS of audio via sounddevice.
    3. noisereduce cleans the audio.
    4. whisper_model.transcribe() converts speech → text.
       Model used: whisper.load_model("small")   ← "small" model
    5. extract_name_from_text() strips filler words → visitor_name.
    6. fuzzy_match_staff() ranks staff names against what was spoken.
    7. Visitor picks official from the CV2 overlay.
    8. locabot_reception.py calls POST /notify with visitor_name + official_name.

    So visitor_name here is the Whisper-transcribed + cleaned name.
    """
    official_name: str
    visitor_name:  str
    photo_b64:     Optional[str] = ""     # webcam JPEG, base64-encoded


class RespondBody(BaseModel):
    """
    Posted by the official's dashboard when they click a response button.
    action: coming | busy | message | redirect
    extra:  message text (for 'message') or staff name (for 'redirect')
    """
    action:   str
    extra:    Optional[str] = ""
    official: Optional[str] = ""


# ─────────────────────────────────────────────────────────────────────────────
#  Routes — Public
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/", summary="Get staff list")
def home():
    """Returns the list of all registered officials (for home screen dropdown)."""
    with OFFICIALS_LOCK:
        staff_list = list(OFFICIALS.keys())
    return {"staff_list": staff_list}


@app.post("/notify", summary="Robot notifies server that a visitor arrived")
def notify(body: NotifyBody):
    # ✅ Validate official exists
    with OFFICIALS_LOCK:
        match = next((k for k in OFFICIALS if k.lower() == body.official_name.lower()), None)
    if not match:
        raise HTTPException(status_code=404, detail=f"Official '{body.official_name}' not found.")

    vid = str(uuid.uuid4())[:8]
    with VISITS_LOCK:
        VISITS[vid] = {
            "visit_id":          vid,
            "official_name":     match,   # use the correctly-cased name from OFFICIALS
            "visitor_name":      body.visitor_name,
            "photo_b64":         body.photo_b64 or "",
            "timestamp":         time.time(),
            "responded":         False,
            "response_action":   None,
            "response_extra":    "",
            "response_summary":  "",
            "response_time_sec": None,
        }
    print(f"[Server] New visit {vid}: {body.visitor_name} → {match}")
    return {"ok": True, "visit_id": vid}

# @app.post("/notify", summary="Robot notifies server that a visitor arrived")
# def notify(body: NotifyBody):
#     """
#     Called by locabot_reception.py after Whisper transcribes the visitor's name
#     and the visitor selects an official from the on-screen overlay.

#     Returns a visit_id that the robot polls for an official's response.
#     """
#     vid = str(uuid.uuid4())[:8]
#     with VISITS_LOCK:
#         VISITS[vid] = {
#             "visit_id":          vid,
#             "official_name":     body.official_name,
#             "visitor_name":      body.visitor_name,
#             "photo_b64":         body.photo_b64 or "",
#             "timestamp":         time.time(),
#             "responded":         False,
#             "response_action":   None,
#             "response_extra":    "",
#             "response_summary":  "",
#             "response_time_sec": None,
#         }
#     print(f"[Server] New visit {vid}: {body.visitor_name} → {body.official_name}")
#     return {"ok": True, "visit_id": vid}


@app.post("/respond/{visit_id}", summary="Official responds to a visit")
def respond(visit_id: str, body: RespondBody):
    """
    Called when an official clicks a response button on their dashboard.
    Updates the visit record so /poll can return the response to the robot.
    """
    action = body.action
    extra  = body.extra or ""

    summaries = {
        "coming":   "On my way 🚶",
        "busy":     "Busy — please wait ⏳",
        "message":  f"Message: {extra}",
        "redirect": f"Redirected to {extra}",
    }
    summary = summaries.get(action, action)

    with VISITS_LOCK:
        if visit_id not in VISITS:
            raise HTTPException(status_code=404, detail="Visit not found.")
        v       = VISITS[visit_id]
        elapsed = time.time() - v["timestamp"]
        v.update(
            responded         = True,
            response_action   = action,
            response_extra    = extra,
            response_summary  = summary,
            response_time_sec = round(elapsed, 1),
        )

    return {"ok": True, "summary": summary}


@app.get("/poll/{visit_id}", summary="Robot polls for official response")
def poll(visit_id: str):
    """
    Called every DASHBOARD_POLL_INTERVAL seconds by locabot_reception.py.
    Returns responded=True + action details once the official has replied.
    """
    with VISITS_LOCK:
        v = VISITS.get(visit_id)
    if not v:
        return {"found": False}
    return {
        "found":            True,
        "responded":        v["responded"],
        "response_action":  v.get("response_action"),
        "response_extra":   v.get("response_extra", ""),
        "response_summary": v.get("response_summary", ""),
    }

@app.get("/visits/{official_name:path}")
def get_visits(official_name: str):
    with OFFICIALS_LOCK:
        if official_name not in OFFICIALS:
            raise HTTPException(status_code=404, detail="Official not found.")
    with VISITS_LOCK:
        result = [
            v for v in VISITS.values()
            if v["official_name"].lower() == official_name.lower()
        ]
    result.sort(key=lambda x: x["timestamp"], reverse=True)
    return {"visits": result}
# @app.get("/visits/{official_name:path}", summary="Get all visits for one official")
# def get_visits(official_name: str):
#     """
#     Called by the official's dashboard frontend to populate their visit list.
#     Filtered by official name (case-insensitive).
#     """
#     with VISITS_LOCK:
#         result = [
#             v for v in VISITS.values()
#             if v["official_name"].lower() == official_name.lower()
#         ]
#     result.sort(key=lambda x: x["timestamp"], reverse=True)
#     return {"visits": result}


@app.get("/dashboard/{official_name:path}")
def dashboard(official_name: str):
    with OFFICIALS_LOCK:
        if official_name not in OFFICIALS:
            raise HTTPException(status_code=404, detail="Official not found.")
        staff_list = [n for n in OFFICIALS if n.lower() != official_name.lower()]
    with VISITS_LOCK:
        visits = [
            v for v in VISITS.values()
            if v["official_name"].lower() == official_name.lower()
        ]
    visits.sort(key=lambda x: x["timestamp"], reverse=True)
    return {
        "official_name": official_name,
        "staff_list":    staff_list,
        "visits":        visits,
    }
# @app.get("/dashboard/{official_name:path}", summary="Dashboard context for one official")
# def dashboard(official_name: str):
#     """
#     Returns everything the official's dashboard page needs in one call:
#     - Their own visits list
#     - Other staff names (used for the redirect dropdown)
#     """
#     with OFFICIALS_LOCK:
#         staff_list = [n for n in OFFICIALS if n.lower() != official_name.lower()]
#     with VISITS_LOCK:
#         visits = [
#             v for v in VISITS.values()
#             if v["official_name"].lower() == official_name.lower()
#         ]
#     visits.sort(key=lambda x: x["timestamp"], reverse=True)
#     return {
#         "official_name": official_name,
#         "staff_list":    staff_list,
#         "visits":        visits,
#     }


# ─────────────────────────────────────────────────────────────────────────────
#  Routes — Admin (all require admin session cookie)
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/admin/login", summary="Admin login")
def admin_login(body: AdminLoginBody, request: Request):
    """
    POST { "password": "admin123" }
    Sets a session cookie valid for 1 hour.
    All /admin/api/* routes require this cookie.
    """
    if body.password != ADMIN_PASSWORD:
        raise HTTPException(status_code=401, detail="Wrong password.")
    request.session["admin"] = True
    return {"ok": True, "message": "Logged in."}


@app.get("/admin/logout", summary="Admin logout")
def admin_logout(request: Request):
    """Clears the admin session cookie."""
    request.session.pop("admin", None)
    return {"ok": True, "message": "Logged out."}


@app.get("/admin/api/visits", summary="[Admin] All visits across all officials")
def admin_get_visits(request: Request, _=Depends(require_admin)):
    """Returns every visit record sorted by newest first."""
    with VISITS_LOCK:
        visits = list(VISITS.values())
    visits.sort(key=lambda x: x["timestamp"], reverse=True)
    return {"visits": visits}


@app.get("/admin/api/officials", summary="[Admin] Get all officials")
def admin_get_officials(request: Request, _=Depends(require_admin)):
    """Returns the full officials directory with emails and phones."""
    with OFFICIALS_LOCK:
        return {"officials": dict(OFFICIALS)}


@app.post("/admin/api/officials", summary="[Admin] Add or edit an official")
def admin_add_official(
    body: OfficialBody,
    request: Request,
    _=Depends(require_admin),
):
    """
    Add a new official or edit an existing one.
    To rename: pass original_name = old name, name = new name.
    Saves to officials.json and syncs to locabot_reception.py automatically.
    """
    name  = body.name.strip()
    email = body.email.strip()
    phone = (body.phone or "").strip()
    orig  = body.original_name

    if not name or not email:
        raise HTTPException(status_code=400, detail="Name and email are required.")

    with OFFICIALS_LOCK:
        if orig and orig in OFFICIALS:
            del OFFICIALS[orig]       # remove old entry when renaming
        OFFICIALS[name] = {"email": email, "phone": phone}
        save_officials(dict(OFFICIALS))

    return {"ok": True}


@app.delete("/admin/api/officials/{name:path}", summary="[Admin] Remove an official")
def admin_delete_official(
    name: str,
    request: Request,
    _=Depends(require_admin),
):
    """
    Deletes an official by name.
    Saves to officials.json and syncs to locabot_reception.py automatically.
    """
    with OFFICIALS_LOCK:
        if name not in OFFICIALS:
            raise HTTPException(status_code=404, detail="Official not found.")
        del OFFICIALS[name]
        save_officials(dict(OFFICIALS))
    return {"ok": True}
