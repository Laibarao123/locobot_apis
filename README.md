# 🤖 Locabot — AI Reception Management System

![Python](https://img.shields.io/badge/Python-3.8+-blue?style=flat-square&logo=python)
![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-green?style=flat-square&logo=fastapi)
![Flask](https://img.shields.io/badge/Flask-2.0+-lightgrey?style=flat-square&logo=flask)
![Whisper](https://img.shields.io/badge/OpenAI-Whisper-orange?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)

> An intelligent reception robot system that uses **face recognition**, **speech-to-text (Whisper)**, and a **real-time web dashboard** to manage visitors and notify staff automatically.

---

## ✨ Features

- 🎙️ **Whisper Speech-to-Text** — Visitor speaks their name, Whisper transcribes it automatically
- 👤 **Face Recognition** — Recognizes returning visitors and greets them by name
- 📊 **Real-time Dashboard** — Officials see visitor notifications instantly and respond with one click
- 🛡️ **Admin Panel** — Add, edit, remove staff members; changes sync to robot automatically
- 📧 **Email Fallback** — If official doesn't respond, visitor gets email notification sent
- 🔁 **Redirect System** — Officials can redirect visitors to other staff members
- 💬 **Leave a Message** — Visitor can type a message if official is unreachable
- 📷 **Visitor Photo** — Webcam snapshot sent along with notification

---

## 🏗️ Project Structure

```
locabot/
│
├── main.py                  # Entry point — runs FastAPI server
├── locabot_api.py           # All FastAPI routes & business logic
├── locabot_reception.py     # Robot side — camera, Whisper, face recognition
├── dashboard_server.py      # Flask dashboard server (alternative)
│
├── officials.json           # Staff directory (auto-generated, gitignored)
├── officials.example.json   # Sample staff file — copy and rename
├── face_db.pkl              # Face database (auto-generated, gitignored)
│
├── captures/                # Visitor photos (auto-generated, gitignored)
├── requirements.txt
├── .gitignore
└── README.md
```

---

## ⚙️ How It Works

```
Visitor walks in
      ↓
Camera detects face (3 sec hold)
      ↓
Face recognized? → Greet by name / Ask for name via Whisper
      ↓
Visitor says who they want to meet
      ↓
Fuzzy match against staff list → On-screen selection overlay
      ↓
POST /notify → Official's dashboard shows visitor card + photo
      ↓
Official clicks: Coming / Busy / Message / Redirect
      ↓
Robot displays official's response to visitor
```

---

## 🚀 Setup & Installation

### 1. Clone the repo

```bash
git clone https://github.com/your-username/locabot.git
cd locabot
```

### 2. Create virtual environment

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Mac/Linux
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure staff

```bash
# Copy the example file
cp officials.example.json officials.json

# Edit with your actual staff details
```

### 5. Configure email (optional)

In `locabot_reception.py`, update:

```python
EMAIL_SENDER   = "your_email@gmail.com"
EMAIL_PASSWORD = "your_app_password"   # Gmail App Password
```

---

## ▶️ Running the System

### Start the API server

```bash
python main.py
```

| URL | Description |
|-----|-------------|
| `http://localhost:5050` | Home — staff selection |
| `http://localhost:5050/docs` | Swagger API docs |
| `http://localhost:5050/admin` | Admin panel (password: `admin123`) |
| `http://localhost:5050/dashboard/<name>` | Official's visitor dashboard |

### Start the robot (separate machine or terminal)

```bash
python locabot_reception.py
```

> Make sure `DASHBOARD_URL` in `locabot_reception.py` points to your server IP.

---

## 🔌 API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Get staff list |
| `POST` | `/notify` | Robot notifies server of visitor |
| `POST` | `/respond/{visit_id}` | Official responds to visit |
| `GET` | `/poll/{visit_id}` | Robot polls for official response |
| `GET` | `/visits/{official_name}` | Get all visits for one official |
| `GET` | `/dashboard/{official_name}` | Dashboard context for official |
| `POST` | `/admin/login` | Admin login |
| `GET` | `/admin/api/officials` | Get all officials |
| `POST` | `/admin/api/officials` | Add or edit official |
| `DELETE` | `/admin/api/officials/{name}` | Remove official |

---

## 📦 Requirements

```
fastapi
uvicorn
flask
openai-whisper
face-recognition
opencv-python
sounddevice
noisereduce
numpy
requests
pywin32
python-multipart
starlette
pydantic
```

> ⚠️ **Windows only** — `pywin32` (for TTS/Zira voice) is Windows-specific. On Linux/Mac, replace `win32com` TTS with `pyttsx3`.

---

## 🔒 Security Notes

- Change `ADMIN_PASSWORD` in both `locabot_api.py` and `dashboard_server.py` before deploying
- Move secrets to a `.env` file in production
- `officials.json` contains staff emails — keep it in `.gitignore`
- Session secret key should be changed from default

---

## 📁 officials.example.json

```json
{
  "John Doe": {
    "email": "john@yourcompany.com",
    "phone": "+1-555-0100"
  },
  "Jane Smith": {
    "email": "jane@yourcompany.com",
    "phone": "+1-555-0101"
  }
}
```

Copy this file to `officials.json` and fill in your actual staff details. You can also add staff directly from the Admin Panel.

---

## 👩‍💻 Built With

- [FastAPI](https://fastapi.tiangolo.com/) — Backend API
- [Flask](https://flask.palletsprojects.com/) — Dashboard server
- [OpenAI Whisper](https://github.com/openai/whisper) — Speech recognition
- [face_recognition](https://github.com/ageitgey/face_recognition) — Face detection & matching
- [OpenCV](https://opencv.org/) — Camera & overlays
- [sounddevice](https://python-sounddevice.readthedocs.io/) — Audio recording

---

## 📄 License

MIT License — feel free to use and modify.

---

*Made with ❤️ — Locabot Reception System*
