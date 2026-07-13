import sqlite3
import os
import urllib.parse
import requests
import time
import argparse

def extract_domain(url):
    """
    Extracts the clean domain name (e.g., example.com) from a URL.
    """
    if not url or url == 'N/A':
        return None
    try:
        parsed = urllib.parse.urlparse(url)
        domain = parsed.netloc
        if domain.startswith("www."):
            domain = domain[4:]
        return domain if domain else None
    except Exception:
        return None

def enrich_leads_with_hunter(api_key, db_path="outreach.db", limit=50):
    """
    Queries Hunter.io Domain Search API to find business emails for scraped websites.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Get leads that have a website but no email address
    cursor.execute("""
    SELECT id, name, website FROM leads
    WHERE website IS NOT NULL AND website != 'N/A' AND (email IS NULL OR email = '')
    LIMIT ?
    """, (limit,))
    
    leads = cursor.fetchall()
    if not leads:
        print("No leads found that require email enrichment.")
        conn.close()
        return

    print(f"Starting enrichment for {len(leads)} domains using Hunter.io API...")
    
    updated_count = 0
    
    for lead_id, name, website in leads:
        domain = extract_domain(website)
        if not domain:
            continue
            
        print(f"Searching domain: {domain} ({name})...")
        url = "https://api.hunter.io/v2/domain-search"
        params = {
            'domain': domain,
            'api_key': api_key
        }
        
        try:
            response = requests.get(url, params=params)
            if response.status_code == 200:
                data = response.json().get('data', {})
                emails = data.get('emails', [])
                
                if emails:
                    # Select the first email address (usually the most prominent or verified)
                    best_email = emails[0].get('value')
                    print(f"-> Found email: {best_email}")
                    
                    cursor.execute("""
                    UPDATE leads
                    SET email = ?, status = 'pending'
                    WHERE id = ?
                    """, (best_email, lead_id))
                    conn.commit()
                    updated_count += 1
                else:
                    print("-> No public emails found for this domain.")
            else:
                print(f"-> API Error ({response.status_code}): {response.text}")
                # If we hit billing or rate limits, stop
                if response.status_code in [401, 429, 452]:
                    break
        except Exception as e:
            print(f"-> Request failed: {e}")
            
        # Respect Hunter.io API rate limits (1 call per second for free accounts)
        time.sleep(1)
        
    conn.close()
    print(f"\nEnrichment complete. Updated {updated_count} leads with verified emails.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Enrich lead database with emails using Hunter.io API.")
    parser.add_argument("--limit", type=int, default=50, help="Maximum number of leads to enrich in this run")
    parser.add_argument("--db", default="outreach.db", help="Path to SQLite database")
    args = parser.parse_args()

    hunter_key = os.environ.get("HUNTER_API_KEY")
    if not hunter_key:
        print("Error: HUNTER_API_KEY environment variable is not set.")
        print("Please set it in your terminal:")
        print("  PowerShell: $env:HUNTER_API_KEY=\"your_key\"")
        print("  CMD:        set HUNTER_API_KEY=your_key")
        print("You can get a free API key with 25 monthly requests from https://hunter.io")
        exit(1)

    enrich_leads_with_hunter(hunter_key, args.db, args.limit)
