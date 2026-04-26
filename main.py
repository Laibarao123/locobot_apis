"""
Locabot — Entry Point
=====================
Run:  python main.py
  or: uvicorn main:app --host 0.0.0.0 --port 5050 --reload
"""

import socket
import uvicorn
from locobot_api import app          # noqa: F401  (re-exported for uvicorn)

if __name__ == "__main__":
    port = 5050
    ip   = socket.gethostbyname(socket.gethostname())
    print("=" * 55)
    print("  Locabot FastAPI Server  v1.0")
    print(f"  Docs  → http://localhost:{port}/docs")
    print(f"  Local → http://localhost:{port}")
    print(f"  Net   → http://{ip}:{port}")
    print("=" * 55)
    uvicorn.run("locobot_api:app", host="0.0.0.0", port=port, reload=True)