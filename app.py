from fastapi import FastAPI, HTTPException, BackgroundTasks, UploadFile, File, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import os
import pandas as pd
import shutil
import base64
from datetime import datetime
from fastapi.responses import Response
from dotenv import load_dotenv, set_key
import sender_logic
from sender_logic import csv_lock

app = FastAPI(title="Email Outreach API")

# Enable CORS - Very Permissive for Local Dev
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(BASE_DIR, "hr_leads.csv")
ENV_PATH = os.path.join(BASE_DIR, ".env")
TEMPLATE_PATH = "querysafe_templatefounder.html"

class ConfigUpdate(BaseModel):
    EMAIL_HOST: str = None
    EMAIL_PORT: str = None
    EMAIL_HOST_USER: str = None
    EMAIL_HOST_PASSWORD: str = None
    ANTHROPIC_API_KEY: str = None
    GEMINI_API_KEY: str = None
    TRACKING_BASE_URL: str = None

class TemplateUpdate(BaseModel):
    content: str
    subject: str = None

class SendRequest(BaseModel):
    sender: str = "anuj"
    limit: int = 100
    delay: int = 5

class SingleSendRequest(BaseModel):
    email: str
    sender: str = "anuj"

@app.get("/api/stats")
async def get_stats():
    try:
        if not os.path.exists(CSV_PATH):
            return {"total": 0, "sent": 0, "pending": 0, "is_running": False}
            
        with csv_lock:
            df = pd.read_csv(CSV_PATH)
            df.columns = df.columns.str.strip()
        
        total = len(df)
        sent = 0
        if "Sent" in df.columns:
            sent = len(df[df["Sent"].astype(str).str.strip().str.upper() == "YES"])
        pending = total - sent
        
        return {
            "total_stats": {
                "total": total,
                "sent": sent,
                "pending": pending
            },
            "is_running": sender_logic.sending_status["is_running"],
            "current_session": {
                "sent": sender_logic.sending_status["sent_count"],
                "failed": sender_logic.sending_status["failed_count"],
                "total": sender_logic.sending_status["total_to_send"],
                "is_running": sender_logic.sending_status["is_running"],
                "current_email": sender_logic.sending_status.get("current_email"),
                "sender": sender_logic.sending_status["current_sender"],
                "last_sent_lead": sender_logic.sending_status["last_sent_lead"],
                "last_error": sender_logic.sending_status.get("last_error")
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/leads")
async def get_leads(limit: int = 50):
    try:
        print(f"Fetching leads from {CSV_PATH}")
        if not os.path.exists(CSV_PATH):
            print(f"CSV not found: {CSV_PATH}")
            return []
        with csv_lock:
            df = pd.read_csv(CSV_PATH)
            df.columns = df.columns.str.strip()
        # Fill NaN to avoid JSON serialization issues
        data = df.head(limit).fillna("").to_dict(orient="records")
        print(f"Successfully fetched {len(data)} leads")
        return data
    except Exception as e:
        print(f"Error fetching leads: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/upload")
async def upload_csv(file: UploadFile = File(...)):
    try:
        if not file.filename.endswith('.csv'):
            raise HTTPException(status_code=400, detail="Only CSV files are allowed")
            
        with csv_lock:
            with open(CSV_PATH, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
        
        # Reset session counters for fresh data
        sender_logic.sending_status["sent_count"] = 0
        sender_logic.sending_status["failed_count"] = 0
        sender_logic.sending_status["current_email"] = None
        sender_logic.sending_status["last_sent_lead"] = None
        sender_logic.sending_status["last_error"] = None
            
        return {"message": f"Successfully uploaded {file.filename} as the active lead list"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/config")
async def get_config():
    load_dotenv(override=True)
    return {
        "EMAIL_HOST": os.getenv("EMAIL_HOST", "smtp.gmail.com"),
        "EMAIL_PORT": os.getenv("EMAIL_PORT", "465"),
        "EMAIL_HOST_USER": os.getenv("EMAIL_HOST_USER", ""),
        "ANTHROPIC_API_KEY": os.getenv("ANTHROPIC_API_KEY", ""),
        "GEMINI_API_KEY": os.getenv("GEMINI_API_KEY", ""),
        "TRACKING_BASE_URL": os.getenv("TRACKING_BASE_URL", "http://localhost:8002")
    }

@app.post("/api/config")
async def update_config(config: ConfigUpdate):
    try:
        if not os.path.exists(ENV_PATH):
            open(ENV_PATH, 'a').close()
            
        for key, value in config.dict().items():
            if value is not None:
                set_key(ENV_PATH, key, value)
        
        load_dotenv(override=True)
        return {"message": "Config updated successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/template")
async def get_template(sender: str = "anuj"):
    try:
        filename = "qanujtemplate.html" if sender == "anuj" else "qbrahmanshtemplate.html"
        path = os.path.join(os.path.dirname(__file__), filename)
        
        # Determine subject path
        subj_filename = "qanuj_subject.txt" if sender == "anuj" else "qbrahmansh_subject.txt"
        subj_path = os.path.join(os.path.dirname(__file__), subj_filename)

        content = "Template file not found"
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        
        subject = "{{First Name}} - Question about {{Company}}"
        if os.path.exists(subj_path):
            with open(subj_path, "r", encoding="utf-8") as f:
                subject = f.read()
                
        return {"content": content, "subject": subject}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/template")
async def update_template(template: TemplateUpdate, sender: str = "anuj"):
    try:
        # Save content
        filename = "qanujtemplate.html" if sender == "anuj" else "qbrahmanshtemplate.html"
        path = os.path.join(os.path.dirname(__file__), filename)
        with open(path, "w", encoding="utf-8") as f:
            f.write(template.content)
            
        # Save subject if provided
        if template.subject:
            subj_filename = "qanuj_subject.txt" if sender == "anuj" else "qbrahmansh_subject.txt"
            subj_path = os.path.join(os.path.dirname(__file__), subj_filename)
            with open(subj_path, "w", encoding="utf-8") as f:
                f.write(template.subject)
                
        return {"message": f"Template/Subject for {sender} updated successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/send")
async def start_send(req: SendRequest):
    if sender_logic.start_sending(limit=req.limit, sender=req.sender, delay=req.delay):
        return {"message": f"Sending started successfully (Sender: {req.sender}, Limit: {req.limit})"}
    else:
        return JSONResponse(status_code=400, content={"message": "Sending already in progress"})

@app.post("/api/send-single")
async def send_single(req: SingleSendRequest):
    result = sender_logic.send_single_email(req.email, req.sender)
    if result["success"]:
        return result
    else:
        raise HTTPException(status_code=500, detail=result["error"])

@app.post("/api/stop")
async def stop_send():
    sender_logic.stop_sending()
    return {"message": "Stopping requested"}

@app.get("/api/track/open")
@app.get("/api/track/open/{encoded_email_path}")
async def track_open(request: Request, e: str = None, encoded_email_path: str = None):
    try:
        ua = request.headers.get('User-Agent', 'Unknown')
        skip_header = request.headers.get('ngrok-skip-browser-warning', 'No')
        print(f"Tracking Hit | UA: {ua} | Ngrok-Skip: {skip_header}")
        
        target_encoded = e if e else encoded_email_path
        if not target_encoded:
            return Response(status_code=400)

        try:
            email = base64.urlsafe_b64decode(target_encoded).decode('utf-8').strip().lower()
        except:
            email = base64.b64decode(target_encoded).decode('utf-8').strip().lower()

        print(f"Processing tracking for: {email}")
        
        if os.path.exists(CSV_PATH):
            with csv_lock:
                df = pd.read_csv(CSV_PATH)
                df.columns = df.columns.str.strip()
            
            # Case-insensitive column search
            email_col = next((c for c in df.columns if c.lower() == 'email'), 'Email')
            opened_col = next((c for c in df.columns if c.lower() == 'opened'), 'Opened')
            opened_at_col = next((c for c in df.columns if c.lower() == 'opened_at'), 'Opened_At')
            
            mask = df[email_col].astype(str).str.strip().str.lower() == email
            if mask.any():
                df.loc[mask, opened_col] = "YES"
                df.loc[mask, opened_at_col] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                with csv_lock:
                    df.to_csv(CSV_PATH, index=False)
                print(f"SUCCESS: Tracking updated for {email}")
            else:
                print(f"WARNING: Email {email} not found in CSV")
            
        gif_data = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
        return Response(content=gif_data, media_type="image/gif")
    except Exception as exc:
        print(f"TRACKING ERROR: {exc}")
        gif_data = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
        return Response(content=gif_data, media_type="image/gif")

@app.get("/api/health")
async def health_check():
    return {
        "status": "online",
        "version": "1.1.0-lock-fix",
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

if __name__ == "__main__":
    import uvicorn
    # Use PORT environment variable for deployment compatibility
    port = int(os.environ.get("PORT", 8002))
    uvicorn.run(app, host="0.0.0.0", port=port)
