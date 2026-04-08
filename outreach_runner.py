"""
Unified Outreach Runner
Handles both WhatsApp and Email sending based on 14-day sequence timing
Run this script daily to process all due messages across channels
"""

import os
import sys
import csv
import random
import time
import sys
from datetime import datetime, timedelta
from urllib.parse import quote

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.keys import Keys

from sheets_manager import SheetsManager
from email_sender import EmailSender
from config import (
    STATUS_READY, STATUS_WA_DAY_0, STATUS_EMAIL_DAY_3, STATUS_WA_DAY_7,
    STATUS_EMAIL_DAY_12, STATUS_WA_DAY_18, STATUS_NO_WHATSAPP, STATUS_EMAIL_BOUNCED,
    STATUS_NO_CONTACT, STOP_STATUSES, STATUS_PROGRESSION,
    MAX_DAILY_WHATSAPP, MAX_DAILY_EMAILS,
    WA_MIN_DELAY_SECONDS, WA_MAX_DELAY_SECONDS, WA_SESSION_LIMIT, WA_BREAK_DURATION
)


class OutreachRunner:
    """Unified outreach runner for WhatsApp + Email campaigns"""

    def __init__(self):
        self.sheets = None
        self.email_sender = None
        self.wa_driver = None
        self.wa_wait = None
        self.wa_messages_this_session = 0

        # Stats tracking
        self.stats = {
            'wa_sent': 0,
            'wa_failed': 0,
            'wa_no_whatsapp': 0,
            'email_sent': 0,
            'email_failed': 0,
            'skipped': 0
        }

        # Paths
        if getattr(sys, 'frozen', False):
            self.app_path = os.path.dirname(sys.executable)
        else:
            self.app_path = os.path.dirname(os.path.abspath(__file__))

        self.report_file = os.path.join(self.app_path, "outreach_report.csv")
        self.chrome_profile = os.path.join(self.app_path, "chrome_profile")

    # =========================================================================
    # INITIALIZATION
    # =========================================================================

    def connect_sheets(self):
        """Connect to Google Sheets"""
        try:
            self.sheets = SheetsManager()
            return self.sheets.worksheet is not None
        except Exception as e:
            print(f"❌ Sheets connection error: {e}")
            return False

    def init_email(self):
        """Initialize email sender"""
        try:
            self.email_sender = EmailSender()
            return self.email_sender.connect()
        except Exception as e:
            print(f"❌ Email init error: {e}")
            return False

    def init_whatsapp(self):
        """Initialize WhatsApp Web browser"""
        options = webdriver.ChromeOptions()
        options.add_argument(f"user-data-dir={self.chrome_profile}")
        options.add_argument("--start-maximized")
        options.add_argument("--disable-notifications")
        options.add_experimental_option('excludeSwitches', ['enable-logging'])

        try:
            self.wa_driver = webdriver.Chrome(options=options)
            self.wa_wait = WebDriverWait(self.wa_driver, 30)

            self.wa_driver.get("https://web.whatsapp.com")
            print("\n📱 WhatsApp Web opened.")
            print("   If not logged in, please scan the QR code...")

            # Wait for WhatsApp to load (search box appears)
            self.wa_wait.until(
                EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
            )
            print("✅ WhatsApp Web ready!\n")
            time.sleep(2)
            return True

        except TimeoutException:
            print("❌ WhatsApp Web took too long to load. Please ensure you're logged in.")
            return False
        except Exception as e:
            print(f"❌ WhatsApp init error: {e}")
            return False

    def close_whatsapp(self):
        """Close WhatsApp browser"""
        if self.wa_driver:
            try:
                self.wa_driver.quit()
            except:
                pass
            self.wa_driver = None
            print("📱 WhatsApp browser closed.")

    def close_email(self):
        """Close email connection"""
        if self.email_sender:
            self.email_sender.disconnect()
            self.email_sender = None

    # =========================================================================
    # QUEUE BUILDING
    # =========================================================================

    def build_send_queue(self, df):
        """
        Build queue of messages due for sending today

        Checks each lead's status and timing to determine what to send next.
        Handles email-only flow for leads without valid phone numbers.

        Returns:
            list: [{'index': row_idx, 'channel': 'whatsapp'|'email', ...}, ...]
        """
        queue = []
        self.no_contact_leads = []  # Track leads with no phone AND no email
        now = datetime.now()

        for idx, row in df.iterrows():
            status = str(row.get('Status', '')).strip()

            # Skip if in stop status (replied, converted, etc.)
            if status in STOP_STATUSES:
                continue

            # Skip if no progression defined for this status
            if status not in STATUS_PROGRESSION:
                continue

            progression = STATUS_PROGRESSION[status]
            wait_days = progression['wait_days']

            # Check if enough time has passed since last update
            last_updated = str(row.get('Last_Updated', '')).strip()
            if wait_days > 0 and last_updated:
                try:
                    last_date = datetime.strptime(last_updated[:10], '%Y-%m-%d')
                    days_passed = (now - last_date).days
                    if days_passed < wait_days:
                        continue  # Not ready yet
                except:
                    pass  # If can't parse date, proceed anyway

            # Get contact info
            vendor = str(row.get('Vendor Name', '')).strip()
            phone = self.clean_phone(str(row.get('Phone No', '')))
            email = str(row.get('Email Id', '')).strip().lower()

            channel = progression['channel']
            message_col = progression['message_col']
            next_status = progression['next_status']

            # Get message content
            message = str(row.get(message_col, '')).strip()

            # For email, also get subject
            subject = None
            if channel == 'email':
                subject_col = progression.get('subject_col', '')
                if subject_col:
                    subject = str(row.get(subject_col, '')).strip()
                if not subject:
                    subject = f"Quick question for {vendor}"

            # Validate based on channel
            if channel == 'whatsapp':
                if not phone:
                    # No phone - check if we can do email-only flow
                    if email and '@' in email:
                        # Switch to email-only: send Email Day 3 instead
                        email_message = str(row.get('Email_Day_3', '')).strip()
                        email_subject = str(row.get('Email_Subject_Day3', '')).strip()
                        if not email_subject:
                            email_subject = f"Quick question for {vendor}"

                        if email_message and email_message != 'nan' and len(email_message) >= 10:
                            queue.append({
                                'index': idx,
                                'channel': 'email',
                                'vendor': vendor,
                                'phone': None,
                                'email': email,
                                'message': email_message,
                                'subject': email_subject,
                                'current_status': status,
                                'next_status': STATUS_EMAIL_DAY_3,  # Skip WA, go to email
                                'fit_score': row.get('Fit_Score', 'N/A')
                            })
                    else:
                        # No phone AND no email - mark for no contact
                        self.no_contact_leads.append({
                            'index': idx,
                            'vendor': vendor
                        })
                    continue

                if not message or message == 'nan' or len(message) < 10:
                    continue

            elif channel == 'email':
                if not email or '@' not in email:
                    continue
                if not message or message == 'nan' or len(message) < 10:
                    continue

            queue.append({
                'index': idx,
                'channel': channel,
                'vendor': vendor,
                'phone': phone,
                'email': email,
                'message': message,
                'subject': subject,
                'current_status': status,
                'next_status': next_status,
                'fit_score': row.get('Fit_Score', 'N/A')
            })

        return queue

    def clean_phone(self, phone):
        """Clean and format phone number for WhatsApp"""
        if not phone:
            return None

        phone = str(phone).replace(' ', '').replace('-', '').replace('(', '').replace(')', '').replace('.', '')

        if not phone or phone.lower() == 'nan':
            return None

        if phone.startswith('+'):
            phone = phone[1:]

        # Indian number handling
        if phone.startswith('0'):
            phone = '91' + phone[1:]

        if len(phone) == 10 and phone.isdigit():
            phone = '91' + phone

        if not phone.isdigit() or len(phone) < 10 or len(phone) > 15:
            return None

        return phone

    # =========================================================================
    # SENDING
    # =========================================================================

    def send_whatsapp(self, phone, message):
        """Send WhatsApp message via WhatsApp Web"""
        try:
            encoded_msg = quote(message)
            url = f"https://web.whatsapp.com/send?phone={phone}&text={encoded_msg}"

            self.wa_driver.get(url)
            time.sleep(5)

            # Check for invalid number popup
            try:
                WebDriverWait(self.wa_driver, 8).until(
                    EC.presence_of_element_located((
                        By.XPATH,
                        "//div[contains(text(),'Phone number shared via url is invalid')]"
                    ))
                )
                return False, "No WhatsApp on this number"
            except TimeoutException:
                pass  # No error popup, continue

            # Find and click send button
            try:
                send_btn = WebDriverWait(self.wa_driver, 15).until(
                    EC.element_to_be_clickable((
                        By.XPATH,
                        "//div[@id='main']//footer//button[.//span[@data-icon='send']]"
                    ))
                )
                time.sleep(0.5)
                self.wa_driver.execute_script("arguments[0].click();", send_btn)
            except TimeoutException:
                # Fallback: press Enter in input
                try:
                    input_box = self.wa_wait.until(
                        EC.presence_of_element_located((
                            By.XPATH,
                            "//div[@id='main']//footer//div[@contenteditable='true']"
                        ))
                    )
                    input_box.send_keys(Keys.ENTER)
                except:
                    return False, "Could not find send button"

            time.sleep(3)
            self.wa_messages_this_session += 1
            return True, "Sent"

        except Exception as e:
            return False, str(e)[:50]

    def send_email(self, to_email, subject, body_html, to_name=None):
        """Send email via SMTP"""
        if not self.email_sender:
            return False, "Email not initialized"

        return self.email_sender.send_email(to_email, subject, body_html, to_name=to_name)

    # =========================================================================
    # STATUS & LOGGING
    # =========================================================================

    def update_status(self, row_index, new_status, channel_failed=None):
        """Update lead status in Google Sheets"""
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        # Override status if channel failed
        if channel_failed == 'whatsapp':
            new_status = STATUS_NO_WHATSAPP
        elif channel_failed == 'email':
            new_status = STATUS_EMAIL_BOUNCED

        updates = {
            'Status': new_status,
            'Last_Updated': now
        }

        try:
            self.sheets.update_lead(row_index, updates)
        except Exception as e:
            print(f"      ⚠️ Sheet update error: {e}")

    def log_result(self, item, status, remark):
        """Log result to CSV file"""
        file_exists = os.path.isfile(self.report_file)

        with open(self.report_file, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(['Timestamp', 'Vendor', 'Channel', 'Contact', 'From_Status', 'To_Status', 'Result', 'Remark'])

            contact = item['phone'] if item['channel'] == 'whatsapp' else item['email']
            writer.writerow([
                datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                item['vendor'],
                item['channel'].upper(),
                contact,
                item['current_status'],
                item['next_status'],
                status,
                remark
            ])

    def wa_random_delay(self):
        """Add random delay between WhatsApp messages"""
        delay = random.randint(WA_MIN_DELAY_SECONDS, WA_MAX_DELAY_SECONDS)
        print(f"      ⏳ Waiting {delay}s before next message...")
        time.sleep(delay)

    def wa_check_break(self):
        """Check if we need a break after session limit"""
        if self.wa_messages_this_session >= WA_SESSION_LIMIT:
            print(f"\n☕ Taking {WA_BREAK_DURATION // 60} minute break (sent {WA_SESSION_LIMIT} messages)...")
            time.sleep(WA_BREAK_DURATION)
            self.wa_messages_this_session = 0
            print("   Break over, resuming...\n")

    # =========================================================================
    # MAIN EXECUTION
    # =========================================================================

    def run(self):
        """Main execution function"""
        print("\n" + "=" * 70)
        print("🚀 UNIFIED OUTREACH RUNNER v4.0")
        print("   WhatsApp + Email | 14-Day Sequence | Google Sheets Integration")
        print("=" * 70)

        # Connect to Google Sheets
        print("\n📊 Connecting to Google Sheets...")
        if not self.connect_sheets():
            print("❌ Failed to connect to Google Sheets")
            return

        # Load only leads with actionable statuses (Ready to Contact, WA - Day 0, etc.)
        df = self.sheets.load_leads_for_outreach()
        if df.empty:
            print("✅ No leads with actionable status found")
            return

        # Build send queue
        queue = self.build_send_queue(df)

        # Update status for leads with no contact info (no phone AND no email)
        if self.no_contact_leads:
            print(f"\n⚠️ Leads with no contact info: {len(self.no_contact_leads)}")
            for lead in self.no_contact_leads:
                self.update_status(lead['index'], STATUS_NO_CONTACT)
                print(f"   → {lead['vendor']} → No Contact Info")

        if not queue:
            print("\n✅ No messages due today!")
            print("   Possible reasons:")
            print("   - No leads with 'Ready to Contact' status")
            print("   - Follow-up timing not reached (Day 3, 7, 12, 18)")
            print("   - All sequences complete or replied")
            return

        # Separate by channel and apply limits
        wa_queue = [q for q in queue if q['channel'] == 'whatsapp'][:MAX_DAILY_WHATSAPP]
        email_queue = [q for q in queue if q['channel'] == 'email'][:MAX_DAILY_EMAILS]

        # Show queue summary
        print(f"\n📋 Today's Send Queue:")
        print(f"   📱 WhatsApp: {len(wa_queue)} messages")
        print(f"   📧 Email: {len(email_queue)} messages")
        print(f"   📊 Total: {len(wa_queue) + len(email_queue)}")

        if wa_queue:
            print(f"\n   WhatsApp breakdown:")
            for status in [STATUS_READY, STATUS_EMAIL_DAY_3, STATUS_EMAIL_DAY_12]:
                count = len([q for q in wa_queue if q['current_status'] == status])
                if count > 0:
                    next_day = {'Ready to Contact': 'Day 0', 'Email - Day 3': 'Day 7', 'Email - Day 12': 'Day 18'}.get(status, '?')
                    print(f"      → {status} → {next_day}: {count}")

        if email_queue:
            print(f"\n   Email breakdown:")
            for status in [STATUS_READY, STATUS_WA_DAY_0, STATUS_WA_DAY_7]:
                count = len([q for q in email_queue if q['current_status'] == status])
                if count > 0:
                    next_day = {'Ready to Contact': 'Day 3 (email-only)', 'WA - Day 0': 'Day 3', 'WA - Day 7': 'Day 12'}.get(status, '?')
                    print(f"      → {status} → {next_day}: {count}")

        # Confirm before sending
        print("\n" + "-" * 50)

        # Check if running in auto mode
        if "--auto" in sys.argv:
            confirm = "yes"
            print("🚀 Auto-starting (scheduled run)...")
        else:
            confirm = input("🚀 Start sending? (yes/no): ").strip().lower()
            if confirm not in ['yes', 'y']:
                print("❌ Cancelled by user")
                return

        # Process WhatsApp queue
        if wa_queue:
            print("\n" + "=" * 50)
            print("📱 SENDING WHATSAPP MESSAGES")
            print("=" * 50)

            if not self.init_whatsapp():
                print("⚠️ WhatsApp init failed - skipping WhatsApp queue")
            else:
                for i, item in enumerate(wa_queue):
                    print(f"\n[WA {i+1}/{len(wa_queue)}] {item['vendor']}")
                    print(f"   Phone: {item['phone']} | Fit: {item['fit_score']}")
                    print(f"   {item['current_status']} → {item['next_status']}")

                    success, remark = self.send_whatsapp(item['phone'], item['message'])

                    if success:
                        print(f"   ✅ SENT!")
                        self.stats['wa_sent'] += 1
                        self.update_status(item['index'], item['next_status'])
                    else:
                        if "No WhatsApp" in remark or "Could not find send button" in remark:
                            print(f"   ⚠️ No WhatsApp: {remark}")
                            self.stats['wa_no_whatsapp'] += 1
                            self.update_status(item['index'], item['next_status'], channel_failed='whatsapp')
                        else:
                            print(f"   ❌ FAILED: {remark}")
                            self.stats['wa_failed'] += 1
                            self.update_status(item['index'], item['next_status'], channel_failed='whatsapp')

                    self.log_result(item, "Sent" if success else "Failed", remark)

                    # Check for break
                    self.wa_check_break()

                    # Delay before next (unless last)
                    if i < len(wa_queue) - 1:
                        self.wa_random_delay()

                self.close_whatsapp()

        # Process Email queue
        if email_queue:
            print("\n" + "=" * 50)
            print("📧 SENDING EMAILS")
            print("=" * 50)

            if not self.init_email():
                print("⚠️ Email init failed - skipping email queue")
            else:
                for i, item in enumerate(email_queue):
                    print(f"\n[Email {i+1}/{len(email_queue)}] {item['vendor']}")
                    print(f"   To: {item['email']} | Fit: {item['fit_score']}")
                    print(f"   Subject: {item['subject'][:50]}...")
                    print(f"   {item['current_status']} → {item['next_status']}")

                    success, remark = self.send_email(
                        item['email'],
                        item['subject'],
                        item['message'],
                        to_name=item['vendor']
                    )

                    if success:
                        print(f"   ✅ SENT!")
                        self.stats['email_sent'] += 1
                        self.update_status(item['index'], item['next_status'])
                    else:
                        print(f"   ❌ FAILED: {remark}")
                        self.stats['email_failed'] += 1

                    self.log_result(item, "Sent" if success else "Failed", remark)

                    # Batch pause check
                    self.email_sender.check_batch_pause()

                    # Delay before next (unless last)
                    if i < len(email_queue) - 1:
                        self.email_sender.random_delay()

                self.close_email()

        # Final summary
        self.print_summary()

    def print_summary(self):
        """Print final results summary"""
        print("\n" + "=" * 70)
        print("✅ OUTREACH SESSION COMPLETE!")
        print("=" * 70)

        print(f"\n📊 Results Summary:")
        print(f"   ─────────────────────────────")
        print(f"   📱 WhatsApp:")
        print(f"      ✅ Sent: {self.stats['wa_sent']}")
        print(f"      ❌ Failed: {self.stats['wa_failed']}")
        print(f"      ⚠️ No WhatsApp: {self.stats['wa_no_whatsapp']}")
        print(f"   ─────────────────────────────")
        print(f"   📧 Email:")
        print(f"      ✅ Sent: {self.stats['email_sent']}")
        print(f"      ❌ Failed: {self.stats['email_failed']}")
        print(f"   ─────────────────────────────")

        total_sent = self.stats['wa_sent'] + self.stats['email_sent']
        total_attempted = total_sent + self.stats['wa_failed'] + self.stats['email_failed'] + self.stats['wa_no_whatsapp']
        if total_attempted > 0:
            success_rate = (total_sent / total_attempted) * 100
            print(f"   📈 Success Rate: {success_rate:.1f}%")

        print(f"\n📄 Detailed report: {self.report_file}")

        print(f"\n💡 Next Steps:")
        print(f"   • Run this script again tomorrow")
        print(f"   • Day 3 emails will be sent 3 days after Day 0 WhatsApp")
        print(f"   • Day 7 WhatsApp will be sent 4 days after Day 3 email")
        print(f"   • Update status to 'Replied' when prospects respond")

        print("\n" + "=" * 70)


# =============================================================================
# CLI ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    try:
        runner = OutreachRunner()
        runner.run()
        input("\nPress Enter to exit...")
    except KeyboardInterrupt:
        print("\n\n⚠️ Interrupted by user")
        print("Progress has been saved to Google Sheets and report file.")
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        input("\nPress"
              " Enter to exit...")