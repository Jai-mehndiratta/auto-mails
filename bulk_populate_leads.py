import os
import sqlite3
import time
import argparse
import sys
import subprocess

# List of target service-based niches where missed calls directly equal lost revenue
TARGET_NICHES = [
    "HVAC companies",
    "Plumbers",
    "Electricians",
    "Locksmiths",
    "Appliance Repair",
    "Towing Services"
]

# List of major US & Canadian cities to build a massive list of leads
TARGET_CITIES = [
    "Toronto, ON",
    "Vancouver, BC",
    "Calgary, AB",
    "Montreal, QC",
    "Chicago, IL",
    "Houston, TX",
    "Denver, CO",
    "Phoenix, AZ",
    "Seattle, WA",
    "Austin, TX",
    "Dallas, TX",
    "Atlanta, GA",
    "Miami, FL",
    "Philadelphia, PA"
]

def run_pipeline_step(location, api_key, db_path="outreach.db"):
    """
    Sequentially runs the fetch and import process for a given query and location.
    """
    for niche in TARGET_NICHES:
        query_str = f"{niche} in {location}"
        print(f"\n==========================================")
        print(f"FETCHING LEADS: {query_str}")
        print(f"==========================================")
        
        # Define output CSV name
        clean_name = query_str.lower().replace(",", "").replace(" ", "_")
        csv_filename = f"temp_{clean_name}.csv"
        
        # Run search script
        fetch_cmd = [
            sys.executable, "fetch_leads.py",
            "--location", query_str,
            "--output", csv_filename
        ]
        
        env = os.environ.copy()
        env["GOOGLE_PLACES_API_KEY"] = api_key
        
        try:
            # Run fetch
            subprocess.run(fetch_cmd, env=env, check=True)
            
            # If CSV exists, import it to database
            if os.path.exists(csv_filename):
                print(f"Importing {csv_filename} to database...")
                import_cmd = [
                    sys.executable, "import_leads.py",
                    "--csv", csv_filename,
                    "--db", db_path
                ]
                subprocess.run(import_cmd, check=True)
                os.remove(csv_filename)
        except Exception as e:
            print(f"Failed to process query '{query_str}': {e}")
            if os.path.exists(csv_filename):
                os.remove(csv_filename)
            continue
            
        # Short cooldown to respect Google Places rate limits
        time.sleep(2)

def main():
    parser = argparse.ArgumentParser(description="Bulk populate the lead database across multiple cities and trade niches.")
    parser.add_argument("--db", default="outreach.db", help="Path to SQLite database")
    args = parser.parse_args()

    api_key = os.environ.get("GOOGLE_PLACES_API_KEY")
    if not api_key:
        print("Error: GOOGLE_PLACES_API_KEY environment variable is not set.")
        return

    # Ensure database is set up
    subprocess.run([sys.executable, "setup_db.py"], check=True)

    print(f"Starting bulk population across {len(TARGET_CITIES)} cities and {len(TARGET_NICHES)} niches...")
    
    for city in TARGET_CITIES:
        run_pipeline_step(city, api_key, args.db)
        
    print("\nBulk population complete! Open your database or run the scraper/sender next.")

if __name__ == "__main__":
    main()
