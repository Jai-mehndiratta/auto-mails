import sqlite3
import os
from datetime import datetime

def initialize_database(db_path="outreach.db"):
    """
    Initializes the SQLite database to track leads, emails, campaign metadata,
    and prevent duplicate sending.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS leads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        address TEXT,
        website TEXT,
        phone TEXT,
        email TEXT UNIQUE,
        status TEXT DEFAULT 'pending', -- pending, emailed, unsubscribed, invalid
        last_contacted TIMESTAMP,
        email_source TEXT,
        email_confidence INTEGER DEFAULT 0,
        emails_all TEXT
    )
    """)
    
    # Create sending logs table to track exactly when and what was sent
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS send_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lead_id INTEGER,
        sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        subject TEXT,
        status TEXT, -- success, failed
        error_message TEXT,
        FOREIGN KEY (lead_id) REFERENCES leads (id)
    )
    """)
    
    # Create campaign metadata table to track campaign start date for dynamic warmup limits
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS campaign_meta (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """)
    
    # Create searched_queries table to track which city/niche queries have been executed
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS searched_queries (
        query TEXT PRIMARY KEY
    )
    """)
    
    # Initialize campaign start date if not present
    cursor.execute("SELECT value FROM campaign_meta WHERE key = 'start_date'")
    if not cursor.fetchone():
        cursor.execute("INSERT INTO campaign_meta (key, value) VALUES ('start_date', ?)", (datetime.now().date().isoformat(),))
    
    conn.commit()
    conn.close()
    print(f"Database initialized successfully at: {os.path.abspath(db_path)}")

if __name__ == "__main__":
    initialize_database()
