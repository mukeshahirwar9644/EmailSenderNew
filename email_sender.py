"""
Email Sender Module
Handles SMTP email sending for outreach campaigns
"""

import smtplib
import ssl
import time
import random
import re
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr
from datetime import datetime

from config import (
    get_email_config,
    EMAIL_MIN_DELAY_SECONDS,
    EMAIL_MAX_DELAY_SECONDS,
    EMAIL_BATCH_SIZE,
    EMAIL_BATCH_PAUSE
)


class EmailSender:
    """SMTP Email Sender with rate limiting and error handling"""

    def __init__(self):
        self.config = get_email_config()
        self.connection = None
        self.emails_sent_this_session = 0
        self.last_send_time = None

    def connect(self):
        """Establish SMTP connection"""
        try:
            if self.config['use_ssl']:
                # SSL connection (port 465)
                context = ssl.create_default_context()
                self.connection = smtplib.SMTP_SSL(
                    self.config['host'],
                    self.config['port'],
                    context=context
                )
            else:
                # TLS connection (port 587)
                self.connection = smtplib.SMTP(
                    self.config['host'],
                    self.config['port']
                )
                self.connection.starttls()

            # Login
            self.connection.login(
                self.config['username'],
                self.config['password']
            )

            print(f"✅ Connected to email server: {self.config['host']}")
            return True

        except smtplib.SMTPAuthenticationError:
            print(f"❌ Email authentication failed. Check username/password.")
            return False
        except Exception as e:
            print(f"❌ Email connection error: {str(e)}")
            return False

    def disconnect(self):
        """Close SMTP connection"""
        if self.connection:
            try:
                self.connection.quit()
                print("📧 Email connection closed.")
            except:
                pass
            self.connection = None

    def send_email(self, to_email, subject, body_html, body_text=None, to_name=None):
        """
        Send a single email

        Args:
            to_email: Recipient email address
            subject: Email subject line
            body_html: HTML body content
            body_text: Plain text body (optional, auto-generated if not provided)
            to_name: Recipient name for personalization

        Returns:
            tuple: (success: bool, message: str)
        """
        if not self.connection:
            if not self.connect():
                return False, "Failed to connect to email server"

        try:
            # Create message
            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['From'] = formataddr((self.config['from_name'], self.config['from_email']))

            if to_name:
                msg['To'] = formataddr((to_name, to_email))
            else:
                msg['To'] = to_email

            # Add plain text version
            if body_text is None:
                # Strip HTML for plain text version
                body_text = re.sub('<[^<]+?>', '', body_html)
                body_text = body_text.replace('&nbsp;', ' ')
                body_text = re.sub(r'\n\s*\n', '\n\n', body_text)

            # Add signature
            body_html_with_sig = body_html
            body_text_with_sig = body_text

            # Attach parts (plain text first, then HTML)
            part1 = MIMEText(body_text_with_sig, 'plain', 'utf-8')
            part2 = MIMEText(body_html_with_sig, 'html', 'utf-8')
            msg.attach(part1)
            msg.attach(part2)

            # Send
            self.connection.sendmail(
                self.config['from_email'],
                to_email,
                msg.as_string()
            )

            self.emails_sent_this_session += 1
            self.last_send_time = datetime.now()

            return True, "Email sent successfully"

        except smtplib.SMTPRecipientsRefused:
            return False, "Invalid recipient email address"
        except smtplib.SMTPSenderRefused:
            return False, "Sender address rejected"
        except smtplib.SMTPDataError as e:
            return False, f"SMTP data error: {str(e)}"
        except smtplib.SMTPServerDisconnected:
            # Try to reconnect once
            self.connection = None
            if self.connect():
                return self.send_email(to_email, subject, body_html, body_text, to_name)
            return False, "Server disconnected and reconnection failed"
        except Exception as e:
            return False, f"Error: {str(e)}"

    def random_delay(self):
        """Add random delay between emails"""
        delay = random.randint(EMAIL_MIN_DELAY_SECONDS, EMAIL_MAX_DELAY_SECONDS)
        print(f"      ⏳ Waiting {delay} seconds...")
        time.sleep(delay)

    def check_batch_pause(self):
        """Check if we need a batch pause"""
        if self.emails_sent_this_session > 0 and self.emails_sent_this_session % EMAIL_BATCH_SIZE == 0:
            print(f"\n☕ Batch pause ({EMAIL_BATCH_PAUSE}s) after {self.emails_sent_this_session} emails...")
            time.sleep(EMAIL_BATCH_PAUSE)
            print("   Resuming...\n")

    def validate_email(self, email):
        """Basic email validation"""
        if not email or not isinstance(email, str):
            return False

        email = email.strip().lower()

        # Basic format check
        if '@' not in email or '.' not in email:
            return False

        # Check for common invalid patterns
        invalid_patterns = ['test@', 'example@', 'noreply@', '@example.', '@test.']
        for pattern in invalid_patterns:
            if pattern in email:
                return False

        return True


def send_single_email(to_email, subject, body_html, to_name=None):
    """
    Convenience function to send a single email

    Args:
        to_email: Recipient email
        subject: Email subject
        body_html: HTML body
        to_name: Recipient name (optional)

    Returns:
        tuple: (success, message)
    """
    sender = EmailSender()
    try:
        if not sender.connect():
            return False, "Connection failed"

        success, message = sender.send_email(to_email, subject, body_html, to_name=to_name)
        return success, message
    finally:
        sender.disconnect()


def test_email_connection():
    """Test email configuration"""
    print("\n📧 Testing Email Configuration...")
    print("=" * 50)

    config = get_email_config()
    print(f"Host: {config['host']}")
    print(f"Port: {config['port']}")
    print(f"SSL: {config['use_ssl']}")
    print(f"User: {config['username']}")
    print(f"From: {config['from_name']} <{config['from_email']}>")

    if not config['password']:
        print("\n❌ EMAIL_HOST_PASSWORD not set in .env")
        return False

    sender = EmailSender()
    if sender.connect():
        print("\n✅ Email connection successful!")
        sender.disconnect()
        return True
    else:
        print("\n❌ Email connection failed!")
        return False


def send_test_email(to_email):
    """Send a test email"""
    print(f"\n📧 Sending test email to {to_email}...")

    subject = "Test Email from MetricVibes Outreach System"
    body_html = """
    <h2>Test Email ✅</h2>
    <p>This is a test email from the MetricVibes Outreach System.</p>
    <p>If you received this, your email configuration is working correctly!</p>
    <br>
    <p><strong>System Details:</strong></p>
    <ul>
        <li>WhatsApp + Email multi-channel outreach</li>
        <li>14-day intelligent sequence</li>
        <li>Google Sheets integration</li>
        <li>Apollo + BuiltWith enrichment</li>
        <li>Claude-powered personalization</li>
    </ul>
    """

    success, message = send_single_email(to_email, subject, body_html)

    if success:
        print(f"✅ Test email sent successfully!")
    else:
        print(f"❌ Failed to send test email: {message}")

    return success


# =============================================================================
# CLI for testing
# =============================================================================

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        if sys.argv[1] == "test":
            test_email_connection()
        elif sys.argv[1] == "send" and len(sys.argv) > 2:
            send_test_email(sys.argv[2])
        else:
            print("Usage:")
            print("  python email_sender.py test              - Test connection")
            print("  python email_sender.py send <email>      - Send test email")
    else:
        test_email_connection()