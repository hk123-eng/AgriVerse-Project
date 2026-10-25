"""Entry point for a Hugging Face Space with the Gradio SDK (free tier): starts the AgriVerse FastAPI app on port 7860.

Settings come from environment variables / Space secrets. JWT_SECRET is generated at start-up when it is not set
(logins then reset on restart, like the free Space's storage). OFFICER_PASSWORD, if set, creates a district officer.
"""
import os
import secrets
import subprocess
import sys

BACKEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend")
os.environ.setdefault("APP_ENV", "prod")
if len(os.environ.get("JWT_SECRET", "")) < 32:
    os.environ["JWT_SECRET"] = secrets.token_urlsafe(48)
os.chdir(BACKEND)

if os.environ.get("OFFICER_PASSWORD"):
    district = os.environ.get("OFFICER_DISTRICT", "Pune")
    subprocess.run([sys.executable, "-m", "app.cli", "create-admin",
                    "--username", os.environ.get("OFFICER_USERNAME", "officer_pune"),
                    "--name", f"{district} Agriculture Officer", "--phone", "9000000001",
                    "--district", district, "--state", os.environ.get("OFFICER_STATE", "Maharashtra")],
                   env={**os.environ, "ADMIN_PASSWORD": os.environ["OFFICER_PASSWORD"]}, check=False)

sys.exit(subprocess.call([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0",
                          "--port", os.environ.get("PORT", "7860")]))
