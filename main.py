"""
Hermes Dashboard API
Local FastAPI server that exposes Hermes config/state to the web dashboard.
"""

import os
import json
import yaml
import sqlite3
import secrets
import hashlib
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional

from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
import uvicorn

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
CONFIG_FILE = HERMES_HOME / "config.yaml"
ENV_FILE = HERMES_HOME / ".env"
SKILLS_DIR = HERMES_HOME / "skills"
SESSIONS_DB = HERMES_HOME / "sessions.db"
DASHBOARD_CONFIG = HERMES_HOME / "dashboard.json"

app = FastAPI(title="Hermes Dashboard API", version="1.0.0")

# CORS — allow Vercel frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # locked down by API key auth
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

security = HTTPBearer()

# ─── Auth ─────────────────────────────────────────────────────────────────────

def get_dashboard_config() -> dict:
    if DASHBOARD_CONFIG.exists():
        return json.loads(DASHBOARD_CONFIG.read_text())
    return {}

def save_dashboard_config(data: dict):
    DASHBOARD_CONFIG.write_text(json.dumps(data, indent=2))

def verify_api_key(credentials: HTTPAuthorizationCredentials = Depends(security)):
    cfg = get_dashboard_config()
    api_key = cfg.get("api_key")
    if not api_key:
        raise HTTPException(status_code=500, detail="Dashboard not initialized. Run setup first.")
    if not secrets.compare_digest(credentials.credentials, api_key):
        raise HTTPException(status_code=401, detail="Invalid API key")
    return credentials.credentials

# ─── Setup ────────────────────────────────────────────────────────────────────

class SetupRequest(BaseModel):
    password: str
    allowed_origins: Optional[list[str]] = []

@app.post("/setup")
def setup(req: SetupRequest):
    """Initialize dashboard with a password. Only works once."""
    cfg = get_dashboard_config()
    if cfg.get("api_key"):
        raise HTTPException(status_code=400, detail="Already initialized")
    api_key = secrets.token_urlsafe(32)
    save_dashboard_config({
        "api_key": api_key,
        "password_hash": hashlib.sha256(req.password.encode()).hexdigest(),
        "allowed_origins": req.allowed_origins,
        "created_at": datetime.utcnow().isoformat(),
    })
    return {"api_key": api_key, "message": "Dashboard initialized successfully"}

class LoginRequest(BaseModel):
    password: str

@app.post("/login")
def login(req: LoginRequest):
    """Exchange password for API key."""
    cfg = get_dashboard_config()
    if not cfg.get("password_hash"):
        raise HTTPException(status_code=500, detail="Dashboard not initialized")
    provided_hash = hashlib.sha256(req.password.encode()).hexdigest()
    if not secrets.compare_digest(provided_hash, cfg["password_hash"]):
        raise HTTPException(status_code=401, detail="Wrong password")
    return {"api_key": cfg["api_key"]}

# ─── Status ───────────────────────────────────────────────────────────────────

@app.get("/status")
def get_status(api_key: str = Depends(verify_api_key)):
    cfg = {}
    if CONFIG_FILE.exists():
        cfg = yaml.safe_load(CONFIG_FILE.read_text()) or {}

    session_count = 0
    if SESSIONS_DB.exists():
        try:
            conn = sqlite3.connect(str(SESSIONS_DB))
            row = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()
            session_count = row[0] if row else 0
            conn.close()
        except Exception:
            pass

    skill_count = len(list(SKILLS_DIR.rglob("SKILL.md"))) if SKILLS_DIR.exists() else 0

    return {
        "status": "online",
        "model": cfg.get("model", "unknown"),
        "provider": cfg.get("provider", "anthropic"),
        "session_count": session_count,
        "skill_count": skill_count,
        "hermes_home": str(HERMES_HOME),
        "timestamp": datetime.utcnow().isoformat(),
    }

# ─── Memory ───────────────────────────────────────────────────────────────────

MEMORY_FILE = HERMES_HOME / "memory.json"
USER_PROFILE_FILE = HERMES_HOME / "user_profile.json"

@app.get("/memory")
def get_memory(api_key: str = Depends(verify_api_key)):
    result = {}
    if MEMORY_FILE.exists():
        result["memory"] = json.loads(MEMORY_FILE.read_text())
    if USER_PROFILE_FILE.exists():
        result["user_profile"] = json.loads(USER_PROFILE_FILE.read_text())
    return result

class MemoryUpdateRequest(BaseModel):
    target: str  # "memory" or "user_profile"
    content: str

@app.put("/memory")
def update_memory(req: MemoryUpdateRequest, api_key: str = Depends(verify_api_key)):
    if req.target == "memory":
        MEMORY_FILE.write_text(req.content)
    elif req.target == "user_profile":
        USER_PROFILE_FILE.write_text(req.content)
    else:
        raise HTTPException(status_code=400, detail="Invalid target")
    return {"success": True}

# ─── Config ───────────────────────────────────────────────────────────────────

@app.get("/config")
def get_config(api_key: str = Depends(verify_api_key)):
    if not CONFIG_FILE.exists():
        return {"config": ""}
    return {"config": CONFIG_FILE.read_text()}

class ConfigUpdateRequest(BaseModel):
    content: str

@app.put("/config")
def update_config(req: ConfigUpdateRequest, api_key: str = Depends(verify_api_key)):
    # Validate YAML before saving
    try:
        yaml.safe_load(req.content)
    except yaml.YAMLError as e:
        raise HTTPException(status_code=400, detail=f"Invalid YAML: {e}")
    CONFIG_FILE.write_text(req.content)
    return {"success": True}

# ─── Skills ───────────────────────────────────────────────────────────────────

@app.get("/skills")
def list_skills(api_key: str = Depends(verify_api_key)):
    skills = []
    if SKILLS_DIR.exists():
        for skill_file in sorted(SKILLS_DIR.rglob("SKILL.md")):
            try:
                content = skill_file.read_text()
                # Parse frontmatter
                name = skill_file.parent.name
                description = ""
                for line in content.split("\n"):
                    if line.startswith("description:"):
                        description = line.replace("description:", "").strip().strip('"')
                        break
                category = str(skill_file.parent.parent.relative_to(SKILLS_DIR))
                if category == ".":
                    category = "general"
                skills.append({
                    "name": name,
                    "description": description,
                    "category": category,
                    "path": str(skill_file),
                })
            except Exception:
                pass
    return {"skills": skills, "count": len(skills)}

@app.get("/skills/{skill_name}")
def get_skill(skill_name: str, api_key: str = Depends(verify_api_key)):
    for skill_file in SKILLS_DIR.rglob("SKILL.md"):
        if skill_file.parent.name == skill_name:
            return {"name": skill_name, "content": skill_file.read_text()}
    raise HTTPException(status_code=404, detail="Skill not found")

# ─── Cron Jobs ────────────────────────────────────────────────────────────────

CRON_DB = HERMES_HOME / "cron" / "jobs.db"

@app.get("/cron")
def list_cron_jobs(api_key: str = Depends(verify_api_key)):
    if not CRON_DB.exists():
        return {"jobs": []}
    try:
        conn = sqlite3.connect(str(CRON_DB))
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, name, schedule, status, last_run, next_run, prompt FROM jobs ORDER BY created_at DESC"
        ).fetchall()
        jobs = [dict(row) for row in rows]
        conn.close()
        return {"jobs": jobs}
    except Exception as e:
        return {"jobs": [], "error": str(e)}

@app.post("/cron/{job_id}/pause")
def pause_cron_job(job_id: str, api_key: str = Depends(verify_api_key)):
    if not CRON_DB.exists():
        raise HTTPException(status_code=404, detail="No cron database found")
    conn = sqlite3.connect(str(CRON_DB))
    conn.execute("UPDATE jobs SET status='paused' WHERE id=?", (job_id,))
    conn.commit()
    conn.close()
    return {"success": True}

@app.post("/cron/{job_id}/resume")
def resume_cron_job(job_id: str, api_key: str = Depends(verify_api_key)):
    if not CRON_DB.exists():
        raise HTTPException(status_code=404, detail="No cron database found")
    conn = sqlite3.connect(str(CRON_DB))
    conn.execute("UPDATE jobs SET status='active' WHERE id=?", (job_id,))
    conn.commit()
    conn.close()
    return {"success": True}

# ─── Sessions ─────────────────────────────────────────────────────────────────

@app.get("/sessions")
def list_sessions(limit: int = 20, api_key: str = Depends(verify_api_key)):
    if not SESSIONS_DB.exists():
        return {"sessions": []}
    try:
        conn = sqlite3.connect(str(SESSIONS_DB))
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, title, created_at, updated_at FROM sessions ORDER BY updated_at DESC LIMIT ?",
            (limit,)
        ).fetchall()
        sessions = [dict(row) for row in rows]
        conn.close()
        return {"sessions": sessions}
    except Exception as e:
        return {"sessions": [], "error": str(e)}

# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7821))
    print(f"🚀 Hermes Dashboard API starting on http://localhost:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port, reload=False)
