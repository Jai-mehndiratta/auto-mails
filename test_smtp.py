import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

def test_connection():
    sender_email = os.environ.get("SMTP_USER")
    sender_password = os.environ.get("SMTP_PASSWORD")
    smtp_server = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
    
    try:
        smtp_port = int(os.environ.get("SMTP_PORT", "465"))
    except ValueError:
        smtp_port = 465

    if not sender_email or not sender_password:
        print("Error: SMTP_USER and SMTP_PASSWORD environment variables are not set.")
        return

    print(f"Connecting to {smtp_server}:{smtp_port}...")
    
    msg = MIMEMultipart()
    msg['From'] = sender_email
    msg['To'] = sender_email  # Send to yourself for testing
    msg['Subject'] = "HVAC Outreach System: SMTP Connection Test"
    
    body = "Congratulations! Your SMTP connection and App Password are functioning correctly."
    msg.attach(MIMEText(body, 'plain'))

    try:
        if smtp_port == 465:
            server = smtplib.SMTP_SSL(smtp_server, smtp_port)
        else:
            server = smtplib.SMTP(smtp_server, smtp_port)
            server.starttls()
            
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, sender_email, msg.as_string())
        server.quit()
        print("Success: Test email sent to yourself successfully!")
    except Exception as e:
        print(f"Failed to send test email: {e}")

if __name__ == "__main__":
    test_connection()
