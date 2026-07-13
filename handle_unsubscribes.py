import os
import sqlite3
import imaplib
import email
from email.header import decode_header
import argparse

def process_unsubscribes(db_path="outreach.db"):
    """
    Checks the Gmail inbox for incoming emails with the word 'unsubscribe',
    extracts the sender email, and updates their status in the database to prevent further emails.
    """
    imap_server = "imap.gmail.com"
    email_user = os.environ.get("SMTP_USER")
    email_pass = os.environ.get("SMTP_PASSWORD")

    if not email_user or not email_pass:
        print("Error: SMTP_USER and SMTP_PASSWORD environment variables are required.")
        return

    print("Connecting to Gmail IMAP server to scan for unsubscribes...")
    try:
        # Establish connection
        mail = imaplib.IMAP4_SSL(imap_server)
        mail.login(email_user, email_pass)
        mail.select("inbox")
        
        # Search for unread emails or any emails containing 'unsubscribe'
        # We search specifically for the term 'unsubscribe' in the subject or body
        status, messages = mail.search(None, '(BODY "unsubscribe")')
        
        if status != "OK":
            print("No matching unsubscribe emails found or search failed.")
            mail.logout()
            return
            
        mail_ids = messages[0].split()
        if not mail_ids:
            print("No unsubscribe requests found in inbox.")
            mail.logout()
            return
            
        print(f"Found {len(mail_ids)} potential unsubscribe messages. Parsing senders...")
        
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        unsubscribed_emails = []

        for mail_id in mail_ids:
            # Fetch email headers and body
            res, msg_data = mail.fetch(mail_id, "(RFC822)")
            for response_part in msg_data:
                if isinstance(response_part, tuple):
                    msg = email.message_from_bytes(response_part[1])
                    
                    # Get sender email address
                    from_header = msg.get("From")
                    if from_header:
                        # Extract email address between angle brackets if present
                        sender_email = None
                        if "<" in from_header and ">" in from_header:
                            sender_email = from_header.split("<")[1].split(">")[0].strip().lower()
                        else:
                            sender_email = from_header.strip().lower()
                            
                        if sender_email:
                            unsubscribed_emails.append(sender_email)
                            
        if unsubscribed_emails:
            # Dedup list
            unsubscribed_emails = list(set(unsubscribed_emails))
            print(f"Unsubscribing {len(unsubscribed_emails)} email addresses in database...")
            
            for unsub_email in unsubscribed_emails:
                cursor.execute("""
                UPDATE leads
                SET status = 'unsubscribed'
                WHERE email = ?
                """, (unsub_email,))
                
                if cursor.rowcount > 0:
                    print(f"-> Unsubscribed: {unsub_email}")
                
            conn.commit()
        else:
            print("No valid sender emails parsed.")
            
        conn.close()
        mail.logout()
        print("Unsubscribe check complete.")
        
    except Exception as e:
        print(f"Failed to check unsubscribes: {e}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check Gmail inbox for unsubscribe requests and update lead database.")
    parser.add_argument("--db", default="outreach.db", help="Path to SQLite database")
    args = parser.parse_args()
    
    process_unsubscribes(args.db)
