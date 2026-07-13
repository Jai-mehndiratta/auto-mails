import os
import argparse
import subprocess
import sys

def run_command(command_list):
    """
    Helper to execute a command and stream output.
    """
    process = subprocess.Popen(command_list, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in process.stdout:
        print(line, end="")
    process.wait()
    return process.returncode

def main():
    parser = argparse.ArgumentParser(description="HVAC Outreach Pipeline Orchestrator")
    parser.add_argument("--location", required=True, help="Location to search (e.g. 'Austin, TX')")
    parser.add_argument("--name", required=True, help="Your name for email signature")
    parser.add_argument("--company", required=True, help="Your company name")
    parser.add_argument("--limit", type=int, default=10, help="Emails to send in this run")
    parser.add_argument("--delay", type=int, default=60, help="Seconds to wait between emails")
    
    args = parser.parse_args()
    
    # Generate temporary output filename
    clean_loc = args.location.lower().replace(",", "").replace(" ", "_")
    csv_filename = f"temp_leads_{clean_loc}.csv"
    
    print("=== Step 1: Initializing Database ===")
    if run_command([sys.executable, "setup_db.py"]) != 0:
        print("Database initialization failed.")
        return

    print("\n=== Step 2: Fetching Business Listings ===")
    if not os.environ.get("GOOGLE_PLACES_API_KEY"):
        print("Error: GOOGLE_PLACES_API_KEY environment variable is not set.")
        return
        
    fetch_cmd = [sys.executable, "fetch_leads.py", "--location", args.location, "--output", csv_filename]
    if run_command(fetch_cmd) != 0:
        print("Fetching leads failed.")
        return

    print("\n=== Step 3: Ingesting Leads into Database ===")
    import_cmd = [sys.executable, "import_leads.py", "--csv", csv_filename]
    if run_command(import_cmd) != 0:
        print("Importing leads failed.")
        return
        
    # Clean up the temporary CSV
    if os.path.exists(csv_filename):
        os.remove(csv_filename)

    # Optional Enrichment
    hunter_key = os.environ.get("HUNTER_API_KEY")
    if hunter_key:
        print("\n=== Step 4: Enriching Leads with Email Addresses ===")
        enrich_cmd = [sys.executable, "enrich_leads.py"]
        run_command(enrich_cmd)
    else:
        print("\n=== Step 4: Skip Email Enrichment (No HUNTER_API_KEY set) ===")
        print("Note: To find email addresses automatically, sign up at hunter.io and set the HUNTER_API_KEY variable.")

    # Optional Sending
    smtp_user = os.environ.get("SMTP_USER")
    smtp_pass = os.environ.get("SMTP_PASSWORD")
    if smtp_user and smtp_pass:
        print("\n=== Step 5: Executing Outreach Campaign ===")
        send_cmd = [
            sys.executable, "send_emails.py",
            "--name", args.name,
            "--company", args.company,
            "--limit", str(args.limit),
            "--delay", str(args.delay)
        ]
        run_command(send_cmd)
    else:
        print("\n=== Step 5: Skip Sending (SMTP Credentials Not Configured) ===")
        print("Set SMTP_USER and SMTP_PASSWORD environment variables to start sending emails.")

    print("\n=== Pipeline Processing Complete ===")

if __name__ == "__main__":
    main()
