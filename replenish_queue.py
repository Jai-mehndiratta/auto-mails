import os
import sqlite3
import subprocess
import sys
import random
from datetime import datetime

# Pre-defined list of niches and cities
TARGET_NICHES = ["HVAC companies", "Plumbers", "Electricians", "Locksmiths", "Appliance Repair", "Towing Services"]

TARGET_CITIES = [
    "Toronto, ON", "Vancouver, BC", "Calgary, AB", "Montreal, QC",
    "Chicago, IL", "Houston, TX", "Denver, CO", "Phoenix, AZ", 
    "Seattle, WA", "Austin, TX", "Dallas, TX", "Atlanta, GA", 
    "Miami, FL", "Philadelphia, PA"
]

def calculate_warmup_limit(db_path="outreach.db", start_limit=5, increment_per_day=2, max_limit=45):
    """
    Calculates the current daily limit based on days elapsed.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT value FROM campaign_meta WHERE key = 'start_date'")
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        start_date = datetime.now().date()
    else:
        try:
            start_date = datetime.strptime(row[0], "%Y-%m-%d").date()
        except ValueError:
            start_date = datetime.now().date()
            
    days_elapsed = (datetime.now().date() - start_date).days
    return min(start_limit + (days_elapsed * increment_per_day), max_limit)

def get_pending_count(db_path="outreach.db"):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM leads WHERE email IS NOT NULL AND email != '' AND status = 'pending'")
    count = cursor.fetchone()[0]
    conn.close()
    return count

def find_unsearched_query(db_path="outreach.db"):
    """
    Generates all niche/city combinations and returns the first one that has not been executed yet.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Get all already executed queries
    cursor.execute("SELECT query FROM searched_queries")
    searched = set([row[0] for row in cursor.fetchall()])
    
    conn.close()
    
    # Shuffle combinations to vary target focus
    combinations = []
    for city in TARGET_CITIES:
        for niche in TARGET_NICHES:
            query = f"{niche} in {city}"
            if query not in searched:
                combinations.append(query)
                
    if not combinations:
        return None
        
    return random.choice(combinations)

def mark_query_searched(query, db_path="outreach.db"):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("INSERT OR REPLACE INTO searched_queries (query) VALUES (?)", (query,))
    conn.commit()
    conn.close()

def auto_replenish_queue(db_path="outreach.db"):
    api_key = os.environ.get("GOOGLE_PLACES_API_KEY")
    if not api_key:
        print("Auto-replenish: GOOGLE_PLACES_API_KEY not configured. Skipping replenishment.")
        return
        
    limit = calculate_warmup_limit(db_path)
    required_leads = limit * 3
    current_leads = get_pending_count(db_path)
    
    print(f"Auto-replenish check: {current_leads} leads in queue. Need at least {required_leads} (3 days of buffer at current limit of {limit}).")
    
    if current_leads >= required_leads:
        print("Queue has sufficient buffer. No replenishment needed.")
        return
        
    print("Queue is low! Finding a new city/niche combination to scrape...")
    query = find_unsearched_query(db_path)
    
    if not query:
        print("Warning: All configured city and niche combinations have already been queried!")
        return
        
    print(f"Executing auto-replenish query: '{query}'")
    csv_filename = "temp_replenish.csv"
    
    try:
        # Step 1: Fetch leads from Places API
        fetch_cmd = [sys.executable, "fetch_leads.py", "--query", query, "--output", csv_filename]
        subprocess.run(fetch_cmd, env=os.environ, check=True)
        
        # Step 2: Ingest leads
        if os.path.exists(csv_filename):
            import_cmd = [sys.executable, "import_leads.py", "--csv", csv_filename, "--db", db_path]
            subprocess.run(import_cmd, check=True)
            os.remove(csv_filename)
            
            # Step 3: Scrape websites for emails
            print("Crawling websites for emails...")
            enrich_cmd = [sys.executable, "enrich_leads_free.py", "--limit", "40", "--db", db_path]
            subprocess.run(enrich_cmd, check=True)
            
            # Step 4: Log query as completed
            mark_query_searched(query, db_path)
            
            # Verify new count
            new_count = get_pending_count(db_path)
            print(f"Auto-replenish success! Queue increased from {current_leads} to {new_count} leads.")
            
    except Exception as e:
        print(f"Auto-replenish failed during query execution: {e}")
        if os.path.exists(csv_filename):
            os.remove(csv_filename)

if __name__ == "__main__":
    auto_replenish_queue()
