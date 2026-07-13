import sqlite3
import os
import requests
import re
import time
import argparse
from bs4 import BeautifulSoup

import urllib.parse

# Standard regular expression for identifying email addresses in text
EMAIL_REGEX = re.compile(r'[a-zA-Z0-9.\-_+#~]+@[a-zA-Z0-9.\-_]+\.[a-zA-Z]{2,15}')

# Ignore typical false-positive files that match email patterns but are assets or icons
EXCLUDED_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.gif', '.css', '.js', '.svg', '.webp')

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
        return domain.lower() if domain else None
    except Exception:
        return None

def clean_emails(emails_set):
    """
    Filters out common false-positives and image assets.
    """
    valid = []
    for email in emails_set:
        email_lower = email.lower()
        # Avoid asset paths
        if any(email_lower.endswith(ext) for ext in EXCLUDED_EXTENSIONS):
            continue
        # Avoid common false positives in script tags
        if 'example.com' in email_lower or 'email@email.com' in email_lower:
            continue
        valid.append(email)
    return valid

def scrape_emails_from_website(url):
    """
    Loads a business website homepage and extracts visible email patterns in the HTML source.
    """
    if not url or url == 'N/A' or not url.startswith('http'):
        return None
        
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    }
    
    print(f"Scraping website: {url}...")
    try:
        # Use a strict timeout tuple: 3.05s to connect, 5s to read data
        response = requests.get(url, headers=headers, timeout=(3.05, 5))
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Find all text matches
            matches = EMAIL_REGEX.findall(soup.get_text())
            
            # Look at hrefs (e.g. mailto:links)
            for link in soup.find_all('a', href=True):
                href = link['href']
                if href.startswith('mailto:'):
                    email = href.replace('mailto:', '').split('?')[0].strip()
                    matches.append(email)
                    
            clean_matches = clean_emails(set(matches))
            if clean_matches:
                # Return the first found email address
                return clean_matches[0]
    except Exception as e:
        print(f"-> Error loading page {url}: {e}")
        
    return None

def enrich_leads_free(db_path="outreach.db", limit=50):
    """
    Iterates through leads missing emails and parses their websites directly.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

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

    print(f"Starting free email enrichment for {len(leads)} domains...")
    
    updated_count = 0
    domain_cache = {}
    
    for lead_id, name, website in leads:
        domain = extract_domain(website)
        
        # Check cache to avoid hitting the same domain multiple times
        if domain and domain in domain_cache:
            email = domain_cache[domain]
            print(f"Using cached result for domain '{domain}': {email}")
        else:
            email = scrape_emails_from_website(website)
            if domain:
                domain_cache[domain] = email
            # Small delay only when we actually made a web request
            time.sleep(1.5)
        
        if email:
            print(f"-> Found email: {email}")
            try:
                cursor.execute("""
                UPDATE leads
                SET email = ?, status = 'pending'
                WHERE id = ?
                """, (email, lead_id))
                conn.commit()
                updated_count += 1
            except sqlite3.IntegrityError:
                print("-> Email already exists in the database. Skipping to prevent duplicates.")
        else:
            print("-> No email found on homepage.")
            
    conn.close()
    print(f"\nEnrichment complete. Updated {updated_count} leads with emails.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Enrich lead database with emails by scraping business homepages directly.")
    parser.add_argument("--limit", type=int, default=50, help="Maximum number of websites to scrape in this run")
    parser.add_argument("--db", default="outreach.db", help="Path to SQLite database")
    args = parser.parse_args()

    enrich_leads_free(args.db, args.limit)
