"""
Google Sheets Manager Module
Handles all Google Sheets operations with batch updates
"""

import pandas as pd
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime

from config import GOOGLE_SHEETS_CREDS, SPREADSHEET_NAME, WORKSHEET_NAME
from config import STATUS_NEW, STATUS_READY, STATUS_NOT_FIT, MAX_DAILY_OUTREACH
from config import (
    STATUS_WA_DAY_0, STATUS_EMAIL_DAY_3, STATUS_WA_DAY_7,
    STATUS_EMAIL_DAY_12, STATUS_WA_DAY_18, STATUS_NO_WHATSAPP,
    STATUS_PROGRESSION
)


class SheetsManager:
    def __init__(self):
        self.worksheet = None
        self.connect()

    def connect(self):
        """Connect to Google Sheets using service account"""
        try:
            scope = [
                'https://spreadsheets.google.com/feeds',
                'https://www.googleapis.com/auth/drive'
            ]

            creds = Credentials.from_service_account_file(GOOGLE_SHEETS_CREDS, scopes=scope)
            gc = gspread.authorize(creds)

            spreadsheet = gc.open(SPREADSHEET_NAME)
            self.worksheet = spreadsheet.worksheet(WORKSHEET_NAME)

            print(f"✅ Connected to Google Sheets: '{SPREADSHEET_NAME}' / '{WORKSHEET_NAME}'")
            return True

        except FileNotFoundError:
            print(f"❌ Error: {GOOGLE_SHEETS_CREDS} not found")
            print("   Please download your Google Sheets service account JSON key")
            return False
        except Exception as e:
            print(f"❌ Sheets connection error: {str(e)}")
            return False

    def load_leads(self, filter_statuses=None):
        """
        Load leads from Google Sheets as DataFrame

        Args:
            filter_statuses: Optional list of statuses to filter by.
                           If None, loads all leads.
        """
        try:
            data = self.worksheet.get_all_records()
            df = pd.DataFrame(data)

            # Ensure required columns exist
            required_cols = ['Status', 'Fit_Score', 'Last_Updated']
            for col in required_cols:
                if col not in df.columns:
                    df[col] = ''

            total_count = len(df)

            # Filter by statuses if specified
            if filter_statuses:
                df = df[df['Status'].isin(filter_statuses)]
                print(f"📊 Loaded {len(df)} leads (filtered from {total_count} total)")
            else:
                print(f"📊 Loaded {len(df)} leads from Google Sheets")

            return df

        except Exception as e:
            print(f"❌ Error loading data: {str(e)}")
            return pd.DataFrame()

    def load_leads_for_outreach(self):
        """
        Load only leads with actionable statuses for outreach_runner.
        Preserves original row indices for correct sheet updates.
        """
        # All statuses that might need action (in sequence + legacy)
        actionable_statuses = list(STATUS_PROGRESSION.keys())
        return self.load_leads(filter_statuses=actionable_statuses)

    def load_leads_for_research(self):
        """
        Load only new leads for outreach_agent (research/enrichment).
        Preserves original row indices for correct sheet updates.
        """
        return self.load_leads(filter_statuses=[STATUS_NEW, ''])

    def update_lead(self, row_index, updates):
        """
        Update a lead row with batch updates (faster than cell-by-cell)

        Args:
            row_index: DataFrame index
            updates: Dict of {column_name: value}

        Returns:
            bool: Success status
        """
        try:
            headers = self.worksheet.row_values(1)

            # Build batch update (all cells at once)
            batch_data = []
            for col_name, value in updates.items():
                if col_name in headers:
                    col_index = headers.index(col_name) + 1  # 1-indexed
                    cell = gspread.Cell(row_index + 2, col_index, str(value))  # +2 for header
                    batch_data.append(cell)

            if batch_data:
                self.worksheet.update_cells(batch_data, value_input_option='USER_ENTERED')

            return True

        except Exception as e:
            print(f"      ⚠️ Update error: {str(e)}")
            return False

    def get_queue_for_today(self, df):
        """
        Get leads to process today based on status and daily limit

        ONLY processes leads with Status = 'New' or empty

        Returns:
            DataFrame: Leads to process (max MAX_DAILY_OUTREACH)
        """
        # ONLY process New leads - nothing else
        new = df[(df['Status'] == STATUS_NEW) | (df['Status'] == '')].head(MAX_DAILY_OUTREACH)

        print(f"\n📋 Today's Queue:")
        print(f"   - New (needs research): {len(new)}")
        print(f"   - Total: {len(new)}/{MAX_DAILY_OUTREACH}")

        return new

    def get_column_names(self):
        """Get all column names from sheet"""
        try:
            return self.worksheet.row_values(1)
        except:
            return []

    def ensure_columns_exist(self, required_columns):
        """
        Check if required columns exist, add them if missing

        Args:
            required_columns: List of column names
        """
        existing = self.get_column_names()
        missing = [col for col in required_columns if col not in existing]

        if missing:
            print(f"\n⚠️ Missing columns in Google Sheet: {', '.join(missing)}")
            print("   Please add these columns manually:")
            for col in missing:
                print(f"   - {col}")
            return False

        return True

    def add_column(self, column_name, position=None):
        """Add a new column to the sheet"""
        try:
            headers = self.get_column_names()

            if column_name in headers:
                print(f"   Column '{column_name}' already exists")
                return True

            if position is None:
                position = len(headers) + 1

            self.worksheet.insert_cols([[column_name]], position)
            print(f"   ✅ Added column: {column_name}")
            return True

        except Exception as e:
            print(f"   ❌ Error adding column: {str(e)}")
            return False

    def get_stats(self, df):
        """Get statistics about leads (updated for multi-channel)"""
        stats = {
            "total": len(df),
            "new": len(df[(df['Status'] == STATUS_NEW) | (df['Status'] == '')]),
            "ready": len(df[df['Status'] == STATUS_READY]),
            # Multi-channel statuses
            "wa_day_0": len(df[df['Status'] == STATUS_WA_DAY_0]),
            "email_day_3": len(df[df['Status'] == STATUS_EMAIL_DAY_3]),
            "wa_day_7": len(df[df['Status'] == STATUS_WA_DAY_7]),
            "email_day_12": len(df[df['Status'] == STATUS_EMAIL_DAY_12]),
            "complete": len(df[df['Status'] == STATUS_WA_DAY_18]),
            # Legacy statuses (backward compatibility)
            "contacted": len(df[df['Status'].str.contains('Contacted|WA -|Email -', na=False, regex=True)]),
            # Terminal statuses
            "replied": len(df[df['Status'] == 'Replied']),
            "not_fit": len(df[df['Status'].str.contains('Not a Fit', na=False)]),
            "no_whatsapp": len(df[df['Status'] == STATUS_NO_WHATSAPP]),
        }

        return stats

    def print_stats(self, df):
        """Print formatted statistics (updated for multi-channel)"""
        stats = self.get_stats(df)

        print(f"\n📊 Lead Statistics:")
        print(f"   Total leads: {stats['total']}")
        print(f"   ─────────────────────────────")
        print(f"   📝 New: {stats['new']}")
        print(f"   ✅ Ready to contact: {stats['ready']}")
        print(f"   ─────────────────────────────")
        print(f"   📱 WA Day 0: {stats['wa_day_0']}")
        print(f"   📧 Email Day 3: {stats['email_day_3']}")
        print(f"   📱 WA Day 7: {stats['wa_day_7']}")
        print(f"   📧 Email Day 12: {stats['email_day_12']}")
        print(f"   ✅ Sequence Complete: {stats['complete']}")
        print(f"   ─────────────────────────────")
        print(f"   💬 Replied: {stats['replied']}")
        print(f"   ⚠️ No WhatsApp: {stats['no_whatsapp']}")
        print(f"   ❌ Not a fit: {stats['not_fit']}")


def prepare_sheet_update(enriched_data, pitch_data, research_quality):
    """
    Prepare update dictionary for Google Sheets (updated for multi-channel)

    Args:
        enriched_data: Data from enrichment module
        pitch_data: Data from messaging module
        research_quality: Quality score (High/Medium/Low)

    Returns:
        dict: Column updates for sheets_manager
    """
    fit_score = int(pitch_data.get('fit_score', 0))

    # Determine status
    if fit_score < 5:
        status = STATUS_NOT_FIT
    else:
        status = STATUS_READY

    updates = {
        'Status': status,
        'Fit_Score': fit_score,
        'Fit_Reasoning': str(pitch_data.get('fit_reasoning', ''))[:500],
        'Hook_Type': str(pitch_data.get('hook_type', 'generic')),
        'Hook_Used': str(pitch_data.get('hook_used', ''))[:300],

        # WhatsApp messages (Day 0, 7, 18)
        'Day_0': str(pitch_data.get('day_0', '')),
        'Day_7': str(pitch_data.get('day_7', '')),
        'Day_18': str(pitch_data.get('day_18', '')),

        # Email messages (Day 3, 12)
        'Email_Subject_Day3': str(pitch_data.get('email_subject_3', '')),
        'Email_Day_3': str(pitch_data.get('email_day_3', '')),
        'Email_Subject_Day12': str(pitch_data.get('email_subject_12', '')),
        'Email_Day_12': str(pitch_data.get('email_day_12', '')),

        'Recommended_Service': str(pitch_data.get('recommended_service', 'analytics')),
        'Research_Quality': research_quality,
        'Last_Updated': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }

    # Add enrichment data if available
    if enriched_data.get('source') != 'none':
        if enriched_data.get('industry'):
            updates['Industry'] = str(enriched_data['industry'])

        if enriched_data.get('employee_count'):
            updates['Employee_Count'] = str(enriched_data['employee_count'])

        if enriched_data.get('business_type'):
            updates['Business_Type'] = str(enriched_data['business_type'])

        if enriched_data.get('country'):
            updates['Country'] = str(enriched_data['country'])

        if enriched_data.get('website'):
            updates['Website'] = str(enriched_data['website'])

        # Tech stack summary
        tech_stack = enriched_data.get('tech_stack', {})
        if tech_stack and tech_stack.get('categories'):
            tech_summary = f"{len(tech_stack['categories'])} categories"
            if tech_stack.get('analytics'):
                tech_summary += f" | Analytics: {tech_stack['analytics']}"
            if tech_stack.get('javascript'):
                tech_summary += f" | JS: {tech_stack['javascript']}"
            updates['Tech_Stack_Summary'] = tech_summary
        else:
            updates['Tech_Stack_Summary'] = "Not available"

    return updates


def get_required_columns():
    """Return list of all required columns for the outreach system"""
    return [
        # Basic lead info
        'Vendor Name', 'City', 'Country', 'Phone No', 'Email Id',

        # Status tracking
        'Status', 'Fit_Score', 'Last_Updated',

        # Manual input
        'Manual_Notes',

        # Enrichment data
        'Industry', 'Business_Type', 'Employee_Count', 'Website', 'Tech_Stack_Summary',

        # Research metadata
        'Fit_Reasoning', 'Hook_Type', 'Hook_Used', 'Research_Quality', 'Recommended_Service',

        # WhatsApp messages
        'Day_0', 'Day_7', 'Day_18',

        # Email messages
        'Email_Subject_Day3', 'Email_Day_3',
        'Email_Subject_Day12', 'Email_Day_12',
    ]