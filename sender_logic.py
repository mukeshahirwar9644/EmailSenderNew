import smtplib
import ssl
import pandas as pd
import time
import random
import threading
import os
import base64
import traceback
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import make_msgid
from messaging_strategyy import build_querysafe_email
from dotenv import load_dotenv

# Global Lock for CSV operations (Critical for Windows)
csv_lock = threading.Lock()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(BASE_DIR, "hr_leads.csv")

# Global variables to track status
sending_status = {
    "is_running": False,
    "current_index": 0,
    "total_to_send": 0,
    "last_error": None,
    "sent_count": 0,
    "failed_count": 0,
    "current_sender": "Outreach Pro",
    "last_sent_lead": None,
    "current_email": None
}

_stop_event = threading.Event()

def get_sender_config(sender="anuj"):
    load_dotenv(override=True)
    if sender == "bramhansh" or sender == "brahmansh":
        user = os.getenv("LINKEDIN_EMAIL_HOST_USER", "brahmansh.dwivedi@querysafe.in")
        password = os.getenv("LINKEDIN_EMAIL_HOST_PASSWORD", "QuerySafe@2026")
        from_name = "Brahmansh Dwivedi"
        first_name = "Brahmansh"
    else:
        user = os.getenv("EMAIL_HOST_USER", "anuj@querysafe.in")
        password = os.getenv("EMAIL_HOST_PASSWORD", "QuerySafe@2026")
        from_name = os.getenv("FROM_NAME", "Anuj")
        first_name = "Anuj"

    host = os.getenv("EMAIL_HOST", "smtp.hostinger.com")
    port = int(os.getenv("EMAIL_PORT", "465"))
    tracking_base = os.getenv("TRACKING_BASE_URL", "http://localhost:8002")
    
    return {
        "user": user,
        "password": password,
        "from_name": from_name,
        "first_name": first_name,
        "host": host,
        "port": port,
        "tracking_base": tracking_base
    }

def get_custom_subject(sender, first_name, company):
    """Loads custom subject and replaces placeholders."""
    subj_filename = "qanuj_subject.txt" if sender == "anuj" else "qbrahmansh_subject.txt"
    subj_path = os.path.join(BASE_DIR, subj_filename)
    
    subject = f"{first_name} - Question about {company}" # Default
    
    if os.path.exists(subj_path):
        try:
            with open(subj_path, "r", encoding="utf-8") as f:
                subject = f.read().strip()
        except:
            pass
            
    # Replace placeholders
    subject = subject.replace("{{First Name}}", first_name)
    subject = subject.replace("{{Company}}", company)
    subject = subject.replace("{{Company Name}}", company)
    
    return subject

def start_sending(limit=50, sender="anuj", delay=5):
    print(f"DEBUG: [start_sending] REQUESTED: Limit={limit}, Sender={sender}, Delay={delay}")
    if sending_status["is_running"]:
        print("DEBUG: [start_sending] REJECTED: Already running")
        return False
    
    print(f"DEBUG: [start_sending] ACCEPTED: Starting background thread")
    thread = threading.Thread(target=send_bulk_emails_task, args=(limit, sender, delay))
    thread.daemon = True
    thread.start()
    return True

def stop_sending():
    _stop_event.set()
    sending_status["is_running"] = False

def send_single_email(receiver_email, sender="anuj"):
    """Sends a single email to a specific receiver."""
    config = get_sender_config(sender)
    
    if not config["user"] or not config["password"]:
        return {"success": False, "error": "Email credentials not configured"}

    try:
        with csv_lock:
            df = pd.read_csv(CSV_PATH)
            df.columns = df.columns.str.strip()
        
        # Find the lead
        lead_mask = df["Email"].astype(str).str.strip().str.lower() == receiver_email.strip().lower()
        if not lead_mask.any():
            return {"success": False, "error": "Lead not found in database"}
        
        lead_idx = df[lead_mask].index[0]
        row = df.loc[lead_idx]
        
        first_name = str(row.get("First Name", "there"))
        company = str(row.get("Company", "your company"))

        sending_status["current_email"] = receiver_email
        
        try:
            # Generate content
            html_content = build_querysafe_email(first_name, company, sender=sender)
            
            # Inject Tracking Pixel
            encoded_email = base64.b64encode(receiver_email.strip().lower().encode('utf-8')).decode('utf-8')
            tracking_pixel = f'<img src="{config["tracking_base"]}/api/track/open/{encoded_email}" width="1" height="1" style="display:none;">'
            html_content += tracking_pixel

            # Prepare message
            msg = MIMEMultipart()
            msg['From'] = f"{config['from_name']} <{config['user']}>"
            msg['To'] = receiver_email
            msg['Subject'] = get_custom_subject(sender, first_name, company)
            msg['Message-ID'] = make_msgid()
            msg.attach(MIMEText(html_content, 'html'))
            
            # Setup SSL context
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(config["host"], config["port"], context=context) as server:
                server.login(config["user"], config["password"])
                server.send_message(msg)
            
            # Update CSV with lock and retry
            def save_csv_robustly(dataframe):
                for attempt in range(3):
                    try:
                        with csv_lock:
                            dataframe.to_csv(CSV_PATH, index=False)
                        return True
                    except Exception as ex:
                        print(f"DEBUG: Save attempt {attempt+1} failed: {ex}")
                        time.sleep(0.5)
                return False

            df.at[lead_idx, "Sent"] = "YES"
            df.at[lead_idx, "Sent_At"] = time.strftime("%Y-%m-%d %H:%M:%S")
            
            if not save_csv_robustly(df):
                 print(f"CRITICAL: Failed to update CSV status for {receiver_email} after 3 attempts")
            
            return {"success": True, "message": f"Email sent successfully to {receiver_email}"}
            
        finally:
            sending_status["current_email"] = None
            
    except Exception as e:
        print(f"Error sending single email to {receiver_email}: {e}")
        return {"success": False, "error": str(e)}

def send_bulk_emails_task(limit, sender, delay):
    print(f"DEBUG: [send_bulk_emails_task] STARTED for {sender}")
    try:
        sending_status["is_running"] = True
        sending_status["sent_count"] = 0
        sending_status["failed_count"] = 0
        sending_status["current_sender"] = sender
        
        config = get_sender_config(sender)
        if not os.path.exists(CSV_PATH):
            sending_status["last_error"] = "CSV file not found"
            print("ERROR: CSV file not found")
            return

        if not config["user"] or not config["password"]:
            sending_status["last_error"] = f"Email credentials not configured for sender '{sender}'. Check .env file."
            print(f"ERROR: Email credentials empty for sender '{sender}'. USER='{config['user']}', HOST='{config['host']}'")
            return

        with csv_lock:
            df = pd.read_csv(CSV_PATH)
            df.columns = df.columns.str.strip()
        
        # Ensure tracking columns exist and are STRING type to avoid TypeError
        for col in ["Opened", "Opened_At", "Sent", "Sent_At"]:
            if col not in df.columns:
                df[col] = ""
            df[col] = df[col].astype(str).replace("nan", "")

        # Robust filtering for pending leads
        pending_mask = df["Sent"].str.upper() != "YES"
        pending_leads = df[pending_mask]
        
        # Track already sent emails to avoid duplicates IN THIS BATCH or PREVIOUSLY SENT
        sent_emails = set(df[df["Sent"].astype(str).str.strip().str.upper() == "YES"]["Email"].str.strip().str.lower().unique())
        
        print(f"DEBUG: Processing {len(pending_leads)} pending rows. Already sent to {len(sent_emails)} unique addresses.")
        
        sending_status["total_to_send"] = min(len(pending_leads), int(limit))

        # Setup SSL context
        context = ssl.create_default_context()
        
        with smtplib.SMTP_SSL(config["host"], config["port"], context=context) as server:
            server.login(config["user"], config["password"])
            
            count = 0
            for index, row in pending_leads.iterrows():
                # Check for stop or limit BEFORE each send
                if _stop_event.is_set() or count >= int(limit):
                    print(f"DEBUG: Breaking loop. Count: {count}, Limit: {limit}")
                    break
                    
                first_name = str(row.get("First Name", "there"))
                company = str(row.get("Company", "your company"))
                receiver_email = str(row.get("Email", "")).strip().lower()
                
                if not receiver_email or "@" not in receiver_email:
                    sending_status["failed_count"] = int(sending_status["failed_count"]) + 1
                    continue

                # Set current email for UI indicator
                sending_status["current_email"] = receiver_email

                # SKIP if already sent to this email (Duplicate Protection)
                if receiver_email in sent_emails:
                    print(f"DEBUG: Skipping duplicate email: {receiver_email}")
                    # Mark it YES anyway so it doesn't show up as pending
                    try:
                        with csv_lock:
                            # Re-read to get freshest state if possible, though here we just update our copy
                            df.at[index, "Sent"] = "YES"
                            df.to_csv(CSV_PATH, index=False)
                    except:
                        pass
                    continue

                try:
                    # Generate content
                    html_content = build_querysafe_email(first_name, company, sender=sender)
                    
                    # Inject Tracking Pixel
                    # Use urlsafe to avoid issues with + and /
                    encoded_email = base64.urlsafe_b64encode(receiver_email.strip().lower().encode('utf-8')).decode('utf-8')
                    # Use more standard style for high deliverability
                    tracking_pixel = f'<img src="{config["tracking_base"]}/api/track/open?e={encoded_email}" width="1" height="1" style="display:block; border:0; width:1px; height:1px;">'
                    html_content += tracking_pixel

                    # Prepare message
                    msg = MIMEMultipart()
                    msg['From'] = f"{config['from_name']} <{config['user']}>"
                    msg['To'] = receiver_email
                    msg['Subject'] = get_custom_subject(sender, first_name, company)
                    msg['Message-ID'] = make_msgid()
                    msg.attach(MIMEText(html_content, 'html'))
                    
                    server.send_message(msg)
                    
                    # --- SUCCESS ZONE ---
                    # Update status in-memory IMMEDIATELY for UI
                    count += 1
                    sending_status["sent_count"] = int(sending_status["sent_count"]) + 1
                    sending_status["last_sent_lead"] = {"name": first_name, "email": receiver_email}
                    
                    # Update CSV in a separate try block (Failure here should NOT count as 'Failed Email')
                    try:
                        df.at[index, "Sent"] = "YES"
                        df.at[index, "Sent_At"] = time.strftime("%Y-%m-%d %H:%M:%S")
                        
                        saved = False
                        for attempt in range(3):
                            try:
                                with csv_lock:
                                    df.to_csv(CSV_PATH, index=False)
                                saved = True
                                break
                            except Exception as e:
                                print(f"WARNING: CSV save failed (attempt {attempt+1}): {e}")
                                time.sleep(1)
                        
                        if not saved:
                            print(f"CRITICAL: Email sent to {receiver_email} but FAILED to update CSV record.")
                    except Exception as log_err:
                        print(f"INTERNAL ERROR: Failed to update local dataframe state: {log_err}")

                    # Add to sent set to protect against future duplicates in same batch
                    sent_emails.add(receiver_email)
                    
                    # UI Log placeholder: Success for receiver_email
                    print(f"Sent successfully to {receiver_email}")
                    
                    if count < int(limit):
                        # Base delay from user + small random variation (20%)
                        var = max(1, int(delay * 0.2))
                        wait_time = random.uniform(max(1, delay - var), delay + var)
                        print(f"Waiting {wait_time:.1f}s before next send...")
                        time.sleep(wait_time) # Flexible safety delay
                    
                except Exception as e:
                    error_msg = f"Error sending to {receiver_email}: {e}"
                    print(error_msg)
                    with open("debug_errors.log", "a") as f:
                        f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {error_msg}\n")
                        f.write(traceback.format_exc())
                        f.write("-" * 40 + "\n")
                    sending_status["failed_count"] = int(sending_status["failed_count"]) + 1
                    
    except Exception as outer_e:
        print(f"DEBUG: [send_bulk_emails_task] CRITICAL ENGINE ERROR: {outer_e}")
        traceback.print_exc()
        sending_status["last_error"] = str(outer_e)
    finally:
        print("DEBUG: [send_bulk_emails_task] FINISHING - Resetting is_running to False")
        sending_status["is_running"] = False
        sending_status["current_email"] = None
