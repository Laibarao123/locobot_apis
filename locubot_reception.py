import noisereduce as nr
import cv2
import time
import threading
import os
import pickle
import numpy as np
import face_recognition
import win32com.client
import pythoncom
import sounddevice as sd
import whisper
import smtplib
import json
import base64
import requests
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from difflib import SequenceMatcher

# ========== CONFIG ==========
DB_FILE           = "face_db.pkl"
TRIGGER_TIME      = 3        # seconds face must be present before capture
COOLDOWN_TIME     = 8        # seconds between captures
CAPTURES_DIR      = "captures"
COMPANY_NAME      = "Locabot"
SAMPLE_RATE       = 16000
RECORD_SECONDS    = 6
BEEP_FREQ         = 880
BEEP_DURATION     = 0.3
OFFICIAL_WAIT_SEC = 180      # 3 minutes between retries
MAX_RETRIES       = 3        # max notification attempts

# ========== DASHBOARD CONFIG ==========
DASHBOARD_URL     = "http://localhost:5050"
DASHBOARD_POLL_INTERVAL = 5

os.makedirs(CAPTURES_DIR, exist_ok=True)

# ========== EMAIL CONFIG ==========
EMAIL_SENDER    = "your_email@gmail.com"
EMAIL_PASSWORD  = "your_app_password"
SMTP_SERVER     = "smtp.gmail.com"
SMTP_PORT       = 587

# ========== STAFF DIRECTORY ==========
_STAFF_FALLBACK = {
    "Alice Johnson":  {"email": "alice@company.com",   "phone": "+1-555-0101"},
    "Bob Smith":      {"email": "bob@company.com",     "phone": "+1-555-0102"},
    "Carol Williams": {"email": "carol@company.com",   "phone": "+1-555-0103"},
    "David Brown":    {"email": "david@company.com",   "phone": "+1-555-0104"},
    "Eve Davis":      {"email": "eve@company.com",     "phone": "+1-555-0105"},
}

_session_cache = {"cookie": None, "ts": 0}

def _get_admin_cookie():
    now = time.time()
    if _session_cache["cookie"] and now - _session_cache["ts"] < 300:
        return _session_cache["cookie"]
    try:
        r = requests.post(
            f"{DASHBOARD_URL}/admin/login",
            data={"password": "admin123"},
            allow_redirects=False, timeout=3
        )
        cookie = r.cookies.get("session", "")
        _session_cache["cookie"] = cookie
        _session_cache["ts"] = now
        return cookie
    except Exception:
        return ""

def get_staff_directory():
    try:
        cookie = _get_admin_cookie()
        resp = requests.get(
            f"{DASHBOARD_URL}/admin/api/officials",
            cookies={"session": cookie}, timeout=3
        )
        if resp.status_code == 200:
            officials = resp.json().get("officials", {})
            if officials:
                print(f"[Staff] {len(officials)} officials loaded from dashboard")
                return officials
    except Exception as e:
        print(f"[Staff] Dashboard fetch failed: {e}")

    try:
        if os.path.exists("officials.json"):
            with open("officials.json") as f:
                data = json.load(f)
            if data:
                print(f"[Staff] Loaded {len(data)} from officials.json")
                return data
    except Exception:
        pass

    print("[Staff] Using hardcoded fallback")
    return _STAFF_FALLBACK

# ========== BEEP ==========
def play_beep():
    t    = np.linspace(0, BEEP_DURATION, int(SAMPLE_RATE * BEEP_DURATION), False)
    tone = 0.5 * np.sin(2 * np.pi * BEEP_FREQ * t).astype(np.float32)
    sd.play(tone, SAMPLE_RATE)
    sd.wait()

# ========== TTS ==========
def speak(text):
    def _run():
        try:
            pythoncom.CoInitialize()
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            for voice in speaker.GetVoices():
                if "Zira" in voice.GetDescription():
                    speaker.Voice = voice
                    break
            print(f"[TTS] {text}")
            speaker.Speak(text)
        except Exception as e:
            print(f"[TTS Error] {e}")
        finally:
            pythoncom.CoUninitialize()
    threading.Thread(target=_run, daemon=True).start()

def speak_and_wait(text):
    done = threading.Event()
    def _run():
        try:
            pythoncom.CoInitialize()
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            for voice in speaker.GetVoices():
                if "Zira" in voice.GetDescription():
                    speaker.Voice = voice
                    break
            print(f"[TTS] {text}")
            speaker.Speak(text)
        except Exception as e:
            print(f"[TTS Error] {e}")
        finally:
            pythoncom.CoUninitialize()
            done.set()
    threading.Thread(target=_run, daemon=True).start()
    done.wait(timeout=15)

# ========== WHISPER ==========
print("[Whisper] Loading model (small)...")
whisper_model = whisper.load_model("small")
print("[Whisper] Model ready.")


def record_and_transcribe():
    print(f"[Audio] Recording for {RECORD_SECONDS}s...")

    audio = sd.rec(
        int(RECORD_SECONDS * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32"
    )
    sd.wait()

    audio_np = audio.flatten()

    print("[Audio] Reducing noise...")

    # Noise reduction
    reduced_audio = nr.reduce_noise(y=audio_np, sr=SAMPLE_RATE)

    print("[Whisper] Transcribing...")

    result = whisper_model.transcribe(
        reduced_audio,
        language="en",
        fp16=False
    )

    text = result["text"].strip()

    print(f"[Whisper] Heard: '{text}'")

    return text

def extract_name_from_text(text):
    filler = ["my name is", "i am", "i'm", "its", "it's",
              "the name is", "name is", "called"]
    lower  = text.lower()
    for f in filler:
        lower = lower.replace(f, "").strip()
    words = lower.split()[:3]
    name  = " ".join(w.capitalize() for w in words if w.isalpha())
    return name if name else text.title()[:30]

# ========== FUZZY STAFF MATCHING ==========
def fuzzy_match_staff(spoken_text):
    STAFF_DIR = get_staff_directory()
    spoken_lower = spoken_text.lower().strip()
    scored = []
    for staff_name in STAFF_DIR.keys():
        ratio_full  = SequenceMatcher(None, spoken_lower, staff_name.lower()).ratio()
        parts       = staff_name.lower().split()
        ratio_parts = max(SequenceMatcher(None, spoken_lower, p).ratio() for p in parts)
        spoken_words = spoken_lower.split()
        word_match   = any(SequenceMatcher(None, sw, p).ratio() > 0.75 for sw in spoken_words for p in parts)
        score = max(ratio_full, ratio_parts * 0.9)
        if word_match:
            score = max(score, 0.6)
        scored.append((staff_name, score))
    scored.sort(key=lambda x: x[1], reverse=True)
    return [name for name, _ in scored]

# ========== DASHBOARD NOTIFICATION ==========
def notify_dashboard(official_name, visitor_name, img_path):
    try:
        photo_b64 = ""
        if img_path and os.path.exists(img_path):
            with open(img_path, "rb") as f:
                photo_b64 = base64.b64encode(f.read()).decode("utf-8")

        resp = requests.post(
            f"{DASHBOARD_URL}/notify",
            json={
                "official_name": official_name,
                "visitor_name":  visitor_name,
                "photo_b64":     photo_b64,
            },
            timeout=5
        )
        data = resp.json()
        if data.get("ok"):
            visit_id = data["visit_id"]
            print(f"[Dashboard] Notified — visit_id: {visit_id}")
            return visit_id
    except Exception as e:
        print(f"[Dashboard] Notify failed: {e}")
    return None


def poll_dashboard_response(visit_id, timeout_sec):
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            resp = requests.get(
                f"{DASHBOARD_URL}/poll/{visit_id}",
                timeout=5
            )
            data = resp.json()
            if data.get("responded"):
                print(f"[Dashboard] Response received: {data.get('response_summary')}")
                return data
        except Exception as e:
            print(f"[Dashboard] Poll error: {e}")
        time.sleep(DASHBOARD_POLL_INTERVAL)
    return None


# ========== EMAIL ==========
def send_email_to_official(official_name, official_email,
                            visitor_name, img_path, custom_message=""):
    try:
        msg = MIMEMultipart()
        msg["From"]    = EMAIL_SENDER
        msg["To"]      = official_email
        msg["Subject"] = f"[{COMPANY_NAME}] Visitor Alert: {visitor_name} is here to see you"

        body = (
            f"Dear {official_name},\n\n"
            f"A visitor has arrived at {COMPANY_NAME} and would like to meet you.\n\n"
            f"Visitor Name : {visitor_name}\n"
            f"Time         : {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
        )
        if custom_message:
            body += f"\nMessage from visitor:\n{custom_message}\n"
        body += (
            f"\nPlease reply to this email or come to the reception.\n\n"
            f"Regards,\n{COMPANY_NAME} Reception Bot"
        )
        msg.attach(MIMEText(body, "plain"))

        if img_path and os.path.exists(img_path):
            with open(img_path, "rb") as f:
                img_data = MIMEImage(f.read(), name=os.path.basename(img_path))
                msg.attach(img_data)

        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.send_message(msg)
        print(f"[Email] Sent to {official_email}")
        return True
    except Exception as e:
        print(f"[Email Error] {e}")
        return False

# ========== FACE DATABASE ==========
class FaceDatabase:
    def __init__(self, path):
        self.path    = path
        self.records = []
        self._load()

    def _load(self):
        if os.path.exists(self.path):
            with open(self.path, "rb") as f:
                data = pickle.load(f)
            if isinstance(data, list) and len(data) > 0 and not isinstance(data[0], dict):
                print("[DB] Old format — clearing.")
                self.records = []
                os.remove(self.path)
            else:
                self.records = data
                print(f"[DB] Loaded {len(self.records)} known face(s).")
        else:
            print("[DB] Starting fresh.")

    def _save(self):
        with open(self.path, "wb") as f:
            pickle.dump(self.records, f)

    def find_match(self, encoding, tolerance=0.50):
        if not self.records:
            return None
        known     = [r["encoding"] for r in self.records]
        distances = face_recognition.face_distance(known, encoding)
        idx       = int(np.argmin(distances))
        return self.records[idx] if distances[idx] <= tolerance else None

    def add(self, encoding, image_path, name):
        new_id = len(self.records) + 1
        self.records.append({
            "id":         new_id,
            "name":       name,
            "encoding":   encoding,
            "image_path": image_path,
            "first_seen": time.time()
        })
        self._save()
        print(f"[DB] Saved new visitor: {name} (ID {new_id}). Total: {len(self.records)}")
        return new_id

    def update_name(self, record_id, new_name):
        for r in self.records:
            if r["id"] == record_id:
                r["name"] = new_name
                self._save()
                print(f"[DB] Updated ID {record_id} name to '{new_name}'")
                return


# ============================================================
# OVERLAY 1 — Name Confirmation
# ============================================================
def show_name_confirmation_overlay(best_frame, initial_name):
    WIN = "Name Confirmation"
    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN, 900, 500)

    edited_name = list(initial_name)
    photo       = cv2.resize(best_frame, (380, 420))

    while True:
        canvas      = np.zeros((500, 900, 3), dtype=np.uint8)
        canvas[:]   = (30, 30, 30)
        canvas[40:460, 20:400] = photo

        rx = 430
        cv2.putText(canvas, "Visitor Registration",   (rx, 60),  cv2.FONT_HERSHEY_SIMPLEX, 0.9,  (255, 220, 50),  2)
        cv2.putText(canvas, "Please confirm your name:", (rx, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (200, 200, 200), 1)

        name_str = "".join(edited_name)
        cv2.rectangle(canvas, (rx, 130), (875, 180), (60, 60, 60),    -1)
        cv2.rectangle(canvas, (rx, 130), (875, 180), (100, 200, 100),  2)
        cv2.putText(canvas, name_str + "|", (rx + 10, 165), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (100, 255, 100), 2)

        cv2.putText(canvas, "Type to edit  |  ENTER to confirm", (rx, 215), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (160, 160, 160), 1)
        cv2.putText(canvas, "BACKSPACE to delete  |  ESC to clear",  (rx, 245), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (160, 160, 160), 1)

        cv2.rectangle(canvas, (rx, 290), (rx + 200, 340), (0, 160, 0), -1)
        cv2.putText(canvas, "CONFIRM [ENTER]", (rx + 10, 325), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.putText(canvas, f"Welcome to {COMPANY_NAME}", (rx, 420), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (80, 150, 255), 2)

        cv2.imshow(WIN, canvas)
        key = cv2.waitKey(30) & 0xFF

        if key == 13:
            break
        elif key == 27:
            edited_name = []
        elif key in (8, 127):
            if edited_name:
                edited_name.pop()
        elif 32 <= key <= 126:
            if len(edited_name) < 40:
                edited_name.append(chr(key))

    cv2.destroyWindow(WIN)
    confirmed = "".join(edited_name).strip()
    return confirmed if confirmed else initial_name


# ============================================================
# OVERLAY 2 — Staff Selection
# ============================================================
def show_staff_selection_overlay(visitor_name, sorted_names=None):
    WIN    = "Who would you like to meet?"
    names  = sorted_names if sorted_names else list(get_staff_directory().keys())
    scroll = 0
    VISIBLE = 6
    selected = [None]

    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN, 800, 620)

    ROW_H    = 65
    LIST_TOP = 150
    LIST_LEFT = 40
    LIST_W   = 720

    def draw():
        canvas = np.zeros((620, 800, 3), dtype=np.uint8)
        canvas[:] = (25, 25, 35)

        cv2.rectangle(canvas, (0, 0), (800, 110), (40, 40, 60), -1)
        cv2.putText(canvas, f"Hello, {visitor_name}!", (20, 45),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 220, 50), 2)
        cv2.putText(canvas, "Who would you like to meet?", (20, 80),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (180, 180, 180), 1)

        if sorted_names:
            cv2.putText(canvas, "(Best matches shown first — based on what you said)",
                        (20, 108), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (120, 180, 120), 1)

        visible_names = names[scroll: scroll + VISIBLE]
        for i, name in enumerate(visible_names):
            y_top = LIST_TOP + i * ROW_H
            global_idx = scroll + i

            if global_idx == 0 and sorted_names:
                bg = (30, 65, 40)
                border = (60, 200, 80)
            elif i % 2 == 0:
                bg = (45, 45, 60)
                border = (80, 80, 120)
            else:
                bg = (35, 35, 50)
                border = (70, 70, 110)

            cv2.rectangle(canvas, (LIST_LEFT, y_top),
                          (LIST_LEFT + LIST_W, y_top + ROW_H - 6), bg, -1)
            cv2.rectangle(canvas, (LIST_LEFT, y_top),
                          (LIST_LEFT + LIST_W, y_top + ROW_H - 6), border, 1)

            num_label = str(global_idx + 1)
            cv2.putText(canvas, num_label, (LIST_LEFT + 12, y_top + 40),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 180, 0), 2)
            cv2.putText(canvas, name, (LIST_LEFT + 55, y_top + 40),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.85, (220, 220, 255), 2)

            if global_idx == 0 and sorted_names:
                cv2.putText(canvas, "Best Match", (LIST_LEFT + LIST_W - 130, y_top + 40),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (80, 220, 100), 1)

        if scroll > 0:
            cv2.putText(canvas, "^ Scroll UP (U)", (LIST_LEFT, LIST_TOP - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (140, 140, 200), 1)
        if scroll + VISIBLE < len(names):
            cv2.putText(canvas, "v Scroll DOWN (D)",
                        (LIST_LEFT, LIST_TOP + VISIBLE * ROW_H + 25),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (140, 140, 200), 1)

        cv2.putText(canvas, "Press number key to select  |  ESC to cancel",
                    (20, 600), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (120, 120, 120), 1)

        return canvas

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            for i in range(min(VISIBLE, len(names) - scroll)):
                y_top = LIST_TOP + i * ROW_H
                if LIST_LEFT <= x <= LIST_LEFT + LIST_W and y_top <= y <= y_top + ROW_H - 6:
                    selected[0] = scroll + i
                    return

    cv2.setMouseCallback(WIN, on_mouse)

    while selected[0] is None:
        cv2.imshow(WIN, draw())
        key = cv2.waitKey(30) & 0xFF

        if key == 27:
            cv2.destroyWindow(WIN)
            return None, None

        if ord('1') <= key <= ord('9'):
            idx = (key - ord('1')) + scroll
            if 0 <= idx < len(names):
                selected[0] = idx

        if key in (ord('u'), ord('U'), 82):
            scroll = max(0, scroll - 1)
        if key in (ord('d'), ord('D'), 84):
            scroll = min(max(0, len(names) - VISIBLE), scroll + 1)

    cv2.destroyWindow(WIN)
    chosen_name = names[selected[0]]
    staff_dir = get_staff_directory()
    return chosen_name, staff_dir.get(chosen_name, {"email": "", "phone": ""})


# ============================================================
# OVERLAY 3 — Official Unreachable
# ============================================================
def show_wait_or_message_overlay(visitor_name, official_name):
    WIN = "Official Unreachable"
    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN, 700, 380)

    choice = [None]

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            if 100 <= x <= 320 and 240 <= y <= 300:
                choice[0] = "wait"
            elif 380 <= x <= 600 and 240 <= y <= 300:
                choice[0] = "message"

    cv2.setMouseCallback(WIN, on_mouse)

    while choice[0] is None:
        canvas = np.zeros((380, 700, 3), dtype=np.uint8)
        canvas[:] = (30, 30, 40)

        cv2.putText(canvas, f"I'm afraid {official_name} is unreachable.",
                    (30, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 80, 80), 2)
        cv2.putText(canvas, "I will keep trying. What would you like to do?",
                    (30, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (200, 200, 200), 1)
        cv2.putText(canvas, f"Hello {visitor_name}, please choose:",
                    (30, 165), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (200, 200, 200), 1)

        cv2.rectangle(canvas, (100, 220), (320, 290), (0, 140, 0), -1)
        cv2.putText(canvas, "Wait [W]", (140, 265),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2)

        cv2.rectangle(canvas, (380, 220), (620, 290), (180, 80, 0), -1)
        cv2.putText(canvas, "Leave Msg [M]", (390, 265),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2)

        cv2.putText(canvas, "Press W to wait  |  M to leave a message",
                    (100, 350), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (120, 120, 120), 1)

        cv2.imshow(WIN, canvas)
        key = cv2.waitKey(30) & 0xFF

        if key in (ord('w'), ord('W')):
            choice[0] = "wait"
        elif key in (ord('m'), ord('M')):
            choice[0] = "message"

    cv2.destroyWindow(WIN)
    return choice[0]


# ============================================================
# OVERLAY 4 — Leave a message
# ============================================================
def show_leave_message_overlay(visitor_name, official_name):
    WIN = "Leave a Message"
    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN, 800, 400)

    message_chars = []

    while True:
        canvas = np.zeros((400, 800, 3), dtype=np.uint8)
        canvas[:] = (30, 30, 40)

        cv2.putText(canvas, f"Leave a message for {official_name}",
                    (30, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 220, 50), 2)

        msg_str  = "".join(message_chars)
        words    = msg_str.split(" ")
        lines    = []
        cur_line = ""
        for word in words:
            if len(cur_line) + len(word) + 1 <= 58:
                cur_line = (cur_line + " " + word).lstrip()
            else:
                lines.append(cur_line)
                cur_line = word
        lines.append(cur_line)

        cv2.rectangle(canvas, (30, 80), (770, 280), (50, 50, 65), -1)
        cv2.rectangle(canvas, (30, 80), (770, 280), (100, 180, 100), 2)

        for li, line in enumerate(lines[-5:]):
            cv2.putText(canvas, line, (40, 115 + li * 32),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 255, 200), 1)

        last_line = lines[-1] if lines else ""
        (tw, _), _ = cv2.getTextSize(last_line, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 1)
        cur_x = 40 + tw
        cur_y = 115 + (min(len(lines), 5) - 1) * 32
        cv2.putText(canvas, "|", (cur_x, cur_y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (100, 255, 100), 1)

        cv2.putText(canvas, "Type your message  |  ENTER to send  |  ESC to cancel",
                    (30, 310), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (140, 140, 140), 1)

        cv2.rectangle(canvas, (290, 330), (510, 380), (0, 150, 0), -1)
        cv2.putText(canvas, "SEND [ENTER]", (310, 365),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

        cv2.imshow(WIN, canvas)
        key = cv2.waitKey(30) & 0xFF

        if key == 13:
            break
        elif key == 27:
            cv2.destroyWindow(WIN)
            return ""
        elif key in (8, 127):
            if message_chars:
                message_chars.pop()
        elif 32 <= key <= 126:
            if len(message_chars) < 500:
                message_chars.append(chr(key))

    cv2.destroyWindow(WIN)
    return "".join(message_chars).strip()


# ============================================================
# OVERLAY 5 — Official Response Display
# ============================================================
def show_official_response_overlay(visitor_name, official_name, response_text):
    WIN = "Message from Official"
    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN, 800, 450)

    start_time = time.time()
    AUTO_CLOSE = 15

    while True:
        elapsed   = time.time() - start_time
        remaining = int(AUTO_CLOSE - elapsed)
        if remaining <= 0:
            break

        canvas = np.zeros((450, 800, 3), dtype=np.uint8)
        canvas[:] = (20, 35, 25)

        cv2.rectangle(canvas, (0, 0), (800, 80), (30, 100, 50), -1)
        cv2.putText(canvas, f"Message from {official_name}",
                    (20, 55), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (150, 255, 150), 2)

        words    = response_text.split(" ")
        lines    = []
        cur_line = ""
        for word in words:
            if len(cur_line) + len(word) + 1 <= 55:
                cur_line = (cur_line + " " + word).lstrip()
            else:
                lines.append(cur_line)
                cur_line = word
        lines.append(cur_line)

        cv2.rectangle(canvas, (20, 100), (780, 340), (30, 50, 35), -1)
        cv2.rectangle(canvas, (20, 100), (780, 340), (60, 150, 80), 2)

        for li, line in enumerate(lines[:6]):
            cv2.putText(canvas, line, (35, 140 + li * 35),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.72, (200, 255, 200), 1)

        cv2.putText(canvas, f"Dear {visitor_name}, please wait comfortably.",
                    (20, 375), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (180, 180, 180), 1)

        cv2.putText(canvas, f"Auto-closing in {remaining}s  |  Press ENTER to close",
                    (20, 420), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (100, 100, 100), 1)

        cv2.imshow(WIN, canvas)
        key = cv2.waitKey(100) & 0xFF
        if key in (13, 27):
            break

    cv2.destroyWindow(WIN)


# ============================================================
# MAIN APPLICATION
# ============================================================
class FaceCaptureSystem:

    STATE_IDLE        = "idle"
    STATE_HOLDING     = "holding"
    STATE_PROCESSING  = "processing"
    STATE_COOLDOWN    = "cooldown"

    def __init__(self):
        self.cap = cv2.VideoCapture(0)
        if not self.cap.isOpened():
            print("ERROR: Webcam could not be opened.")
            exit()

        self.face_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
        self.db = FaceDatabase(DB_FILE)

        self.state             = self.STATE_IDLE
        self.face_start_time   = None
        self.last_capture_time = 0
        self.display_text      = "Looking for face..."
        self.display_color     = (200, 200, 200)

    # ----------------------------------------------------------
    # ✅ FIX 2+4 COMBINED: _pick_best_frame — sirf last 3 frames
    # + known_face_locations pass karta hai (no double detection)
    # ----------------------------------------------------------
    def _pick_best_frame(self, frames):
        # FIX 2: Sirf last 3 frames check karo — not entire buffer
        candidates = frames[-3:] if len(frames) >= 3 else frames
        best_frame = candidates[-1]
        best_area  = 0

        for f in candidates:
            if f is None or f.shape[0] < 50 or f.shape[1] < 50:
                continue
            try:
                rgb       = cv2.cvtColor(f, cv2.COLOR_BGR2RGB)
                locations = face_recognition.face_locations(rgb, model="hog")
                for (top, right, bottom, left) in locations:
                    area = (bottom - top) * (right - left)
                    if area > best_area:
                        best_area  = area
                        best_frame = f
            except Exception:
                continue
        return best_frame

    # ----------------------------------------------------------
    # CORE — _process_visitor with ALL 4 speed fixes applied
    # ----------------------------------------------------------
    def _process_visitor(self, frames):
        try:
            best_frame = self._pick_best_frame(frames)  # FIX 2 applied here

            # ✅ FIX 3: Resize to 50% for encoding (speed boost)
            small = cv2.resize(best_frame, (0, 0), fx=0.5, fy=0.5)
            rgb_small = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)

            # ✅ FIX 4: Find locations first, then pass to face_encodings
            # This avoids double detection inside face_encodings()
            locations = face_recognition.face_locations(rgb_small, model="hog")

            if locations:
                encodings = face_recognition.face_encodings(
                    rgb_small, known_face_locations=locations
                )
            else:
                encodings = []

            # Save original full-quality image (not the resized one)
            img_path = self._save_frame(best_frame)

            # ---- BRANCH A: Cannot encode face ----
            if not encodings:
                print("[Process] No encoding — asking for name.")
                self._set_display("Can't read face. Please say your name.", (0, 100, 255))
                speak_and_wait(
                    f"Welcome to {COMPANY_NAME}. "
                    "Sorry, I could not recognise your face. "
                    "Can you please provide your name after the beep?"
                )
                visitor_name = self._collect_name_by_voice()
                if visitor_name:
                    visitor_name = self._confirm_name_on_screen(best_frame, visitor_name)
                    speak_and_wait(f"Thank you, {visitor_name}.")
                    self._set_display(f"Thank you, {visitor_name}!", (0, 255, 200))
                    self._run_meet_flow(visitor_name, best_frame, img_path)
                return

            encoding = encodings[0]
            match    = self.db.find_match(encoding)

            # ---- BRANCH B: Known visitor ----
            if match:
                visitor_name = match.get("name", "").strip()

                if not visitor_name:
                    speak_and_wait(
                        f"Welcome to {COMPANY_NAME}. "
                        "I recognise your face but don't have your name on record. "
                        "Please say your name after the beep."
                    )
                    visitor_name = self._collect_name_by_voice() or "Guest"
                    visitor_name = self._confirm_name_on_screen(best_frame, visitor_name)
                    self.db.update_name(match["id"], visitor_name)

                else:
                    self._set_display(f"Welcome back, {visitor_name}!", (0, 255, 0))
                    speak_and_wait(
                        f"Welcome to {COMPANY_NAME}. "
                        f"I believe you are {visitor_name}. Is that right?"
                    )

                    self._set_display("Are you identified correctly? (Y/N)", (255, 200, 0))
                    identified = self._ask_yes_no_voice()

                    if not identified:
                        speak_and_wait(
                            "Sorry for not being able to recognise you. "
                            "Can you please provide your name after the beep?"
                        )
                        visitor_name = self._collect_name_by_voice() or "Guest"
                        visitor_name = self._confirm_name_on_screen(best_frame, visitor_name)
                        self.db.update_name(match["id"], visitor_name)

                match["image_path"] = img_path
                self.db._save()
                self._run_meet_flow(visitor_name, best_frame, img_path)

            # ---- BRANCH C: Unknown visitor ----
            else:
                self._set_display("New visitor - please say your name.", (0, 255, 255))
                speak_and_wait(
                    f"Welcome to {COMPANY_NAME}. "
                    "Please tell me your name after the beep."
                )
                visitor_name = self._collect_name_by_voice() or "Guest"
                confirmed_name = self._confirm_name_on_screen(best_frame, visitor_name)
                self.db.add(encoding, img_path, confirmed_name)
                visitor_name = confirmed_name

                speak_and_wait(f"Thank you, {visitor_name}.")
                self._set_display(f"Welcome, {visitor_name}!", (0, 255, 200))
                self._run_meet_flow(visitor_name, best_frame, img_path)

        except Exception as e:
            print(f"[Process Error] {e}")
            import traceback; traceback.print_exc()
            self._set_display("Error occurred. Please try again.", (0, 0, 255))
        finally:
            self.last_capture_time = time.time()
            self.state = self.STATE_COOLDOWN

    # ----------------------------------------------------------
    # YES/NO voice detection
    # ----------------------------------------------------------
    def _ask_yes_no_voice(self):
        play_beep()
        time.sleep(0.1)
        raw = record_and_transcribe().lower()
        print(f"[YesNo] Heard: '{raw}'")
        no_words  = ["no", "nope", "wrong", "not", "incorrect", "nah", "negative"]
        yes_words = ["yes", "yeah", "correct", "right", "yep", "yup", "sure", "ok", "okay"]
        for w in no_words:
            if w in raw:
                return False
        for w in yes_words:
            if w in raw:
                return True
        return True

    # ----------------------------------------------------------
    # MEET FLOW
    # ----------------------------------------------------------
    def _run_meet_flow(self, visitor_name, best_frame, img_path):
        speak_and_wait(
            f"Great, {visitor_name}. "
            "Whom would you like to meet today? "
            "Please mention the name after the beep."
        )
        play_beep()
        time.sleep(0.1)
        spoken_name = record_and_transcribe()
        print(f"[Meet] Visitor wants to meet: '{spoken_name}'")

        sorted_names = fuzzy_match_staff(spoken_name)
        self._set_display("Please select the person you wish to meet.", (255, 200, 0))
        official_name, official_info = show_staff_selection_overlay(visitor_name, sorted_names)

        if not official_name:
            speak("No problem. Feel free to ask reception for help.")
            self._set_display("No staff selected. Please ask reception.", (200, 200, 0))
            return

        self._set_display(f"Notifying {official_name}...", (0, 200, 255))
        speak_and_wait(
            f"Thank you. Please wait while I inform {official_name} about you."
        )

        response_data = None
        iteration     = 0

        while iteration < MAX_RETRIES and response_data is None:
            iteration += 1
            print(f"[Meet] Notification attempt {iteration}/{MAX_RETRIES} → {official_name}")

            visit_id = notify_dashboard(official_name, visitor_name, img_path)

            if not visit_id:
                print("[Meet] Dashboard unreachable — falling back to email")
                threading.Thread(
                    target=send_email_to_official,
                    args=(official_name, official_info["email"],
                          visitor_name, img_path),
                    daemon=True
                ).start()

            speak(f"I have informed {official_name}. Please wait a moment.")
            self._set_display(
                f"Waiting for {official_name} to respond... (Attempt {iteration}/{MAX_RETRIES})",
                (0, 200, 255)
            )

            if visit_id:
                deadline = time.time() + OFFICIAL_WAIT_SEC
                while time.time() < deadline:
                    remaining = int(deadline - time.time())
                    self._set_display(
                        f"Waiting for {official_name}... {remaining}s "
                        f"(attempt {iteration}/{MAX_RETRIES})",
                        (0, 180, 255)
                    )
                    try:
                        resp = requests.get(
                            f"{DASHBOARD_URL}/poll/{visit_id}", timeout=4
                        )
                        data = resp.json()
                        if data.get("responded"):
                            response_data = data
                            break
                    except Exception as e:
                        print(f"[Poll] Error: {e}")
                    time.sleep(DASHBOARD_POLL_INTERVAL)
            else:
                wait_start = time.time()
                while time.time() - wait_start < OFFICIAL_WAIT_SEC:
                    remaining = int(OFFICIAL_WAIT_SEC - (time.time() - wait_start))
                    self._set_display(
                        f"Waiting for {official_name}... {remaining}s "
                        f"(attempt {iteration}/{MAX_RETRIES})",
                        (0, 180, 255)
                    )
                    time.sleep(1)

            if response_data:
                break

        # ---- Response received ----
        if response_data:
            action  = response_data.get("response_action", "")
            extra   = response_data.get("response_extra", "")
            summary = response_data.get("response_summary", "")

            if action == "coming":
                spoken_msg  = f"{official_name} is on their way to meet you. Please wait."
                display_msg = f"{official_name} is coming!"
                display_clr = (0, 255, 100)

            elif action == "busy":
                spoken_msg  = (f"{official_name} is currently busy. "
                               "Please have a seat and they will be with you shortly.")
                display_msg = f"{official_name} is busy — please wait."
                display_clr = (0, 180, 255)

            elif action == "message":
                spoken_msg  = f"{official_name} has sent you a message: {extra}"
                display_msg = f"Message from {official_name}"
                display_clr = (100, 200, 255)

            elif action == "redirect":
                spoken_msg  = (f"{official_name} is unavailable. "
                               f"They have redirected you to {extra}. "
                               "Please wait while I inform them.")
                display_msg = f"Redirected to {extra}"
                display_clr = (255, 180, 50)
                redirect_info = get_staff_directory().get(extra)
                if redirect_info:
                    new_vid = notify_dashboard(extra, visitor_name, img_path)
                    if not new_vid:
                        threading.Thread(
                            target=send_email_to_official,
                            args=(extra, redirect_info["email"],
                                  visitor_name, img_path,
                                  f"Redirected by {official_name}"),
                            daemon=True
                        ).start()
            else:
                spoken_msg  = f"{official_name} has responded. {summary}"
                display_msg = summary
                display_clr = (0, 255, 100)

            speak_and_wait(spoken_msg)
            self._set_display(display_msg, display_clr)
            show_official_response_overlay(visitor_name, official_name, summary)

        # ---- No response after MAX_RETRIES ----
        else:
            self._set_display(f"{official_name} is unreachable.", (0, 80, 255))
            speak_and_wait(
                f"Hey, I am afraid {official_name} is unreachable at the moment. "
                f"I will keep trying. "
                f"{visitor_name}, you may wait, or you may leave a message."
            )

            user_choice = show_wait_or_message_overlay(visitor_name, official_name)

            if user_choice == "wait":
                speak(
                    f"Of course, {visitor_name}. "
                    "Please have a seat. I will notify you as soon as "
                    f"{official_name} responds."
                )
                self._set_display(
                    f"{visitor_name} is waiting for {official_name}.",
                    (0, 200, 100)
                )
            else:
                speak_and_wait(
                    f"Please type your message for {official_name} on the screen."
                )
                message_text = show_leave_message_overlay(visitor_name, official_name)

                if message_text:
                    notify_dashboard(official_name, visitor_name, img_path)
                    threading.Thread(
                        target=send_email_to_official,
                        args=(official_name, official_info["email"],
                              visitor_name, img_path, message_text),
                        daemon=True
                    ).start()
                    speak(
                        f"Your message has been recorded and will be delivered "
                        f"to {official_name}. Thank you, {visitor_name}."
                    )
                    self._set_display("Message recorded. Thank you!", (0, 255, 150))
                else:
                    speak("No message recorded. Thank you for visiting.")
                    self._set_display("No message recorded.", (200, 200, 0))

    # ----------------------------------------------------------
    # Voice name collection
    # ----------------------------------------------------------
    def _collect_name_by_voice(self):
        self._set_display("Listening... please say your name.", (255, 200, 0))
        play_beep()
        time.sleep(0.1)
        raw_text = record_and_transcribe()
        name     = extract_name_from_text(raw_text)
        print(f"[Voice] Extracted name: '{name}'")
        return name

    def _confirm_name_on_screen(self, frame, name):
        self._set_display("Please confirm your name on screen.", (200, 200, 0))
        confirmed = show_name_confirmation_overlay(frame, name)
        print(f"[Confirm] Name confirmed: '{confirmed}'")
        return confirmed

    # ----------------------------------------------------------
    # Helpers
    # ----------------------------------------------------------
    def _save_frame(self, frame):
        ts       = int(time.time())
        img_path = os.path.join(CAPTURES_DIR, f"face_{ts}.jpg")
        cv2.imwrite(img_path, frame)
        return img_path

    def _set_display(self, text, color):
        self.display_text  = text
        self.display_color = color

    # ----------------------------------------------------------
    # MAIN LOOP — ✅ FIX 1: Frame skip (har 5th frame buffer mein)
    # ----------------------------------------------------------
    def run(self):
        print("=" * 60)
        print(f"  Face Recognition System  —  {COMPANY_NAME}  |  'q' to quit")
        print(f"  Look into camera for {TRIGGER_TIME}s to be recognised")
        print("=" * 60)

        capture_buffer = []
        frame_counter  = 0   # FIX 1: frame counter for skipping

        while True:
            ret, frame = self.cap.read()
            if not ret:
                break

            now  = time.time()
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            try:
                faces = self.face_cascade.detectMultiScale(
                    gray, scaleFactor=1.1, minNeighbors=5, minSize=(100, 100)
                )
            except cv2.error:
                faces = []
            face_present = len(faces) > 0

            # === STATE MACHINE ===
            if self.state == self.STATE_COOLDOWN:
                elapsed = now - self.last_capture_time
                if elapsed >= COOLDOWN_TIME:
                    self.state = self.STATE_IDLE
                    self._set_display("Looking for face...", (200, 200, 200))
                else:
                    remaining = int(COOLDOWN_TIME - elapsed) + 1
                    self._set_display(f"Please wait: {remaining}s", (0, 165, 255))

            elif self.state == self.STATE_PROCESSING:
                pass

            elif self.state == self.STATE_IDLE:
                capture_buffer = []
                frame_counter  = 0
                if face_present:
                    self.face_start_time = now
                    self.state           = self.STATE_HOLDING
                    self._set_display("Face detected, hold still...", (0, 255, 255))

            elif self.state == self.STATE_HOLDING:
                if not face_present:
                    self.state     = self.STATE_IDLE
                    capture_buffer = []
                    frame_counter  = 0
                    self._set_display("Looking for face...", (200, 200, 200))
                else:
                    frame_counter += 1
                    elapsed = now - self.face_start_time

                    # ✅ FIX 1: Har 5th frame hi buffer mein daalo
                    if frame_counter % 5 == 0:
                        capture_buffer.append(frame.copy())

                    if elapsed >= TRIGGER_TIME:
                        self._set_display("Capturing...", (255, 200, 0))
                        self._draw_overlay(frame, faces)
                        cv2.imshow("Face Recognition System", frame)
                        cv2.waitKey(1)

                        frames_to_process = list(capture_buffer)
                        self.state        = self.STATE_PROCESSING
                        capture_buffer    = []
                        frame_counter     = 0
                        threading.Thread(
                            target=self._process_visitor,
                            args=(frames_to_process,),
                            daemon=True
                        ).start()
                    else:
                        remaining = TRIGGER_TIME - elapsed
                        self._set_display(f"Hold still... {remaining:.1f}s", (0, 255, 255))

            self._draw_overlay(frame, faces)
            cv2.imshow("Face Recognition System", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

        self.cap.release()
        cv2.destroyAllWindows()
        print("Application closed.")

    # ----------------------------------------------------------
    # Drawing helper
    # ----------------------------------------------------------
    def _draw_overlay(self, frame, faces):
        in_cooldown = self.state == self.STATE_COOLDOWN
        box_color   = (0, 100, 200) if in_cooldown else (0, 255, 0)

        for (x, y, w, h) in faces:
            cv2.rectangle(frame, (x, y), (x + w, y + h), box_color, 2)

        cv2.rectangle(frame, (10, 10), (630, 65), (0, 0, 0), -1)
        cv2.putText(frame, self.display_text, (18, 48),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                    self.display_color, 2, cv2.LINE_AA)

        cv2.putText(frame,
                    f"Known visitors in DB: {len(self.db.records)}",
                    (18, frame.shape[0] - 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    (160, 160, 160), 1, cv2.LINE_AA)

        cv2.putText(frame,
                    f"[{self.state.upper()}]",
                    (frame.shape[1] - 180, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    (80, 80, 255), 1, cv2.LINE_AA)


# ========== Entry Point ==========
if __name__ == "__main__":
    app = FaceCaptureSystem()
    app.run()











































































