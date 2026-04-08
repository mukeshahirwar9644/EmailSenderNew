import base64
import pandas as pd
import os
from datetime import datetime

CSV_PATH = "hr_leads.csv"
email = "brahmansh.dutt@metricvibes.com"

print(f"Testing tracking for: {email}")

if os.path.exists(CSV_PATH):
    df = pd.read_csv(CSV_PATH)
    df.columns = df.columns.str.strip()
    
    email_clean = email.strip().lower()
    mask = df["Email"].astype(str).str.strip().str.lower() == email_clean
    
    print(f"Match found: {mask.any()}")
    if mask.any():
        if "Opened" not in df.columns:
            df["Opened"] = ""
        if "Opened_At" not in df.columns:
            df["Opened_At"] = ""
            
        df.loc[mask, "Opened"] = "YES"
        df.loc[mask, "Opened_At"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        df.to_csv(CSV_PATH, index=False)
        print("✅ SUCCESS: CSV updated.")
    else:
        print("❌ ERROR: Email not found in CSV.")
else:
    print("❌ ERROR: CSV file not found.")
