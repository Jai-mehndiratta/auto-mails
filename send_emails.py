import os
import sqlite3
import smtplib
import time
import argparse
import random
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

# Multi-variant B2B Email Templates (Informal, conversational, and catchy without being spammy)
TEMPLATES = [
    {
        "subject": "Quick question about missed calls at {company_name}",
        "body": """Hey there,

I was looking at {company_name} online and had a quick question. 

When your team is busy on-site or out on jobs after hours, what happens to incoming customer calls? 

Usually, if a customer hits voicemail, they just call the next business on their list. We built a simple, human-sounding AI calling agent that picks up instantly, answers questions, and schedules appointments right into your calendar so you don't lose jobs to local competitors.

Would you be open to hearing a quick 2-minute demo of how it sounds?

Best,

{sender_name}
{sender_company}

---
To opt out, reply 'unsubscribe' and we will remove your contact.
"""
    },
    {
        "subject": "quick question for {company_name}",
        "body": """Hi,

I noticed you guys do great HVAC work in {location}. Just wanted to ask: how do you guys currently handle calls when everyone is busy on a service call or if it's after hours?

Most clients won't wait for a callback—they just move to the next search result. We help local service businesses by setting up a conversational AI caller that answers missed calls instantly, answers basic customer questions, and books them in.

Would it be alright if I sent over a short 2-minute recording of how the voice agent sounds?

Thanks,

{sender_name}
{sender_company}

---
Reply 'unsubscribe' if you'd prefer not to hear from us.
"""
    },
    {
        "subject": "How does {company_name} handle after-hours calls?",
        "body": """Hello,

Quick question for the team at {company_name} — when a customer calls after hours or when your dispatch is busy, do they get sent to voicemail?

Since most callers hang up and try the next contractor immediately, missed calls can cost thousands in lost jobs. We set up natural-sounding AI call assistants that pick up 24/7 to answer basic questions and book appointments directly.

If you're open to it, I can send you a quick 2-minute demo of the voice assistant in action. Let me know what you think.

Regards,

{sender_name}
{sender_company}

---
To unsubscribe from future emails, please reply 'unsubscribe'.
"""
    }
]

def extract_city(address):
    """
    Helper function to parse the city from the formatted address string.
    """
    if not address or address == 'N/A':
        return "your area"
    parts = address.split(',')
    if len(parts) >= 2:
        return parts[-3].strip() if len(parts) >= 3 else parts[0].strip()
    return "your area"

def send_email_smtp(smtp_server, smtp_port, sender_email, sender_password, recipient_email, subject, body):
    """
    Sends a single email securely using SMTP with SSL/TLS.
    """
    msg = MIMEMultipart()
    msg['From'] = sender_email
    msg['To'] = recipient_email
    msg['Subject'] = subject
    
    # Standard header to indicate B2B outreach compliance
    msg['Precedence'] = 'bulk'
    
    msg.attach(MIMEText(body, 'plain'))
    
    try:
        if smtp_port == 465:
            server = smtplib.SMTP_SSL(smtp_server, smtp_port)
        else:
            server = smtplib.SMTP(smtp_server, smtp_port)
            server.starttls()
            
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, recipient_email, msg.as_string())
        server.quit()
        return True, None
    except Exception as e:
        return False, str(e)

def calculate_warmup_limit(db_path, start_limit=5, increment_per_day=2, max_limit=45):
    """
    Calculates the daily email sending limit based on days elapsed since the campaign start date.
    This creates a safe, gradual volume warmup pattern.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Fetch campaign start date
    cursor.execute("SELECT value FROM campaign_meta WHERE key = 'start_date'")
    row = cursor.fetchone()
    
    if not row:
        # Fallback if metadata is somehow missing
        start_date_str = datetime.now().date().isoformat()
        cursor.execute("INSERT OR REPLACE INTO campaign_meta (key, value) VALUES ('start_date', ?)", (start_date_str,))
        conn.commit()
    else:
        start_date_str = row[0]
        
    conn.close()
    
    try:
        start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
    except ValueError:
        start_date = datetime.now().date()
        
    days_elapsed = (datetime.now().date() - start_date).days
    
    # Calculate the limit: starts at start_limit and increases by increment_per_day each day
    current_limit = start_limit + (days_elapsed * increment_per_day)
    return min(current_limit, max_limit)

def process_outreach_batch(db_path, override_limit, delay, sender_name, sender_company):
    """
    Finds pending leads with emails, drafts personalized content, sends them, and logs results.
    """
    # Calculate or override daily warmup limit
    if override_limit is not None:
        limit = override_limit
        print(f"Using manual override sending limit: {limit} emails.")
    else:
        limit = calculate_warmup_limit(db_path)
        print(f"Warmup status: Daily sending limit calculated as {limit} emails.")

    smtp_server = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
    try:
        smtp_port = int(os.environ.get("SMTP_PORT", "465"))
    except ValueError:
        smtp_port = 465
        
    sender_email = os.environ.get("SMTP_USER")
    sender_password = os.environ.get("SMTP_PASSWORD")
    
    if not sender_email or not sender_password:
        print("Error: SMTP_USER and SMTP_PASSWORD environment variables must be set.")
        return

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Log total remaining verified leads in the queue
    cursor.execute("SELECT COUNT(*) FROM leads WHERE email IS NOT NULL AND email != '' AND status = 'pending'")
    total_remaining = cursor.fetchone()[0]
    print(f"Queue Status: {total_remaining} verified leads currently waiting in the database.")
    
    # Get leads with emails that are pending
    cursor.execute("""
    SELECT id, name, address, email FROM leads 
    WHERE email IS NOT NULL AND email != '' AND status = 'pending'
    LIMIT ?
    """, (limit,))
    
    leads = cursor.fetchall()
    
    if not leads:
        print("No pending leads with valid email addresses found in the database.")
        conn.close()
        return

    print(f"Starting email batch of {len(leads)} messages...")
    
    sent_count = 0
    for lead_id, name, address, email in leads:
        city = extract_city(address)
        
        # Pick a random template variant to vary email fingerprints and improve deliverability
        template = random.choice(TEMPLATES)
        
        # Customize the template variables
        subject = template["subject"].format(company_name=name)
        body = template["body"].format(
            company_name=name,
            location=city,
            sender_name=sender_name,
            sender_company=sender_company
        )
        
        print(f"Sending to {name} ({email})...")
        success, error = send_email_smtp(
            smtp_server, smtp_port, sender_email, sender_password, email, subject, body
        )
        
        if success:
            print(f"-> Success")
            cursor.execute("""
            UPDATE leads 
            SET status = 'emailed', last_contacted = ? 
            WHERE id = ?
            """, (datetime.now().isoformat(), lead_id))
            
            cursor.execute("""
            INSERT INTO send_logs (lead_id, subject, status)
            VALUES (?, ?, 'success')
            """, (lead_id, subject))
            sent_count += 1
        else:
            print(f"-> Failed: {error}")
            cursor.execute("""
            INSERT INTO send_logs (lead_id, subject, status, error_message)
            VALUES (?, ?, 'failed', ?)
            """, (lead_id, subject, error))
            
        conn.commit()
        
        # Sleep to comply with limits and avoid spam flags
        if sent_count < len(leads):
            print(f"Waiting {delay} seconds before next email...")
            time.sleep(delay)
            
    conn.close()
    print(f"\nBatch complete. Successfully sent {sent_count} emails.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Send rate-limited B2B outreach emails.")
    parser.add_argument("--limit", type=int, default=None, help="Force override of the dynamic daily warmup limit")
    parser.add_argument("--delay", type=int, default=60, help="Delay in seconds between emails")
    parser.add_argument("--name", required=True, help="Your name for the email signature")
    parser.add_argument("--company", required=True, help="Your company name for the signature")
    parser.add_argument("--db", default="outreach.db", help="Path to the SQLite database")
    
    args = parser.parse_args()
    
    process_outreach_batch(args.db, args.limit, args.delay, args.name, args.company)
