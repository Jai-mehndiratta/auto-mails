# B2B Lead Generation & Automated Outreach System

This project is a fully automated, free B2B lead generation and email outreach pipeline. It retrieves local businesses using the Google Places API, scrapes their websites for public contact emails, handles incoming unsubscribe requests to remain compliant, and dispatches rate-limited, personalized emails.

---

## Project Structure

*   `run_pipeline_free.py`: Orchestrates the entire daily workflow (Fetch -> Ingest -> Scrape -> Process Unsubscribes -> Send).
*   `bulk_populate_leads.py`: Mass populates the database with hundreds of prospects across 14 major US/Canadian cities and 6 service industries.
*   `handle_unsubscribes.py`: Connects to Gmail over IMAP, extracts sender emails replying with "unsubscribe", and marks them in the database.
*   `fetch_leads.py`: Retrieves public business data via the Google Places API.
*   `import_leads.py`: Ingests lead lists into the database while filtering out duplicates.
*   `enrich_leads_free.py`: Directly crawls lead homepages to parse contact emails.
*   `send_emails.py`: Distributes emails safely with rotating templates and dynamic daily warmup limits.
*   `outreach.db`: The SQLite database tracking lead states and campaign history.

---

## 1. Automated Unsubscribe Processing
*   **How it works**: Every email sent contains an opt-out footer. 
*   **Automatic Handshake**: Before sending any daily emails, the orchestrator runs `handle_unsubscribes.py`. This logs into your Gmail inbox via IMAP, searches for emails containing the word "unsubscribe", and updates their database status to `unsubscribed`.
*   **Safety**: Leads marked as `unsubscribed` are automatically ignored in future mailings.

---

## 2. Dynamic Warmup & scaling
The sending limit is calculated dynamically to protect your Gmail reputation:
*   **Day 1**: Limits delivery to **5 emails**.
*   **Daily Step**: Increases the daily cap by **2 emails** every day.
*   **Maximum Limit**: Caps automatically at **45 emails/day**. 
*   To sustain this volume, you need a large backlog of leads in the database.

---

## 3. How to Bulk Ingest Leads (Backlog Building)
We have pre-configured a list of **6 high-value niches** (HVAC, Plumbing, Electrical, Locksmiths, Appliance Repair, Towing Services) across **14 major cities**.

To bulk populate your database with 500+ prospects, run:
```powershell
$env:GOOGLE_PLACES_API_KEY="your_places_api_key"
python bulk_populate_leads.py
```
This script queries all target locations and stores them in `outreach.db`.

---

## 4. Deploying via GitHub Actions (Zero-Laptop Setup)

You can run this entirely in the cloud for free using GitHub Actions.

### Steps:
1.  **Create a Private Repository**: Create a private repo on GitHub (e.g., `https://github.com/YOUR_USERNAME/auto-mails`).
2.  **Upload the Project**: Drag and drop all files in this folder into the GitHub repository.
3.  **Add Secrets**: Go to **Settings** -> **Secrets and variables** -> **Actions** -> **New repository secret**:
    *   `GOOGLE_PLACES_API_KEY`: Your Google Places API key.
    *   `SMTP_USER`: `mendiratta.jai12@gmail.com`
    *   `SMTP_PASSWORD`: `iaaq jlqr zgow xsbe`
4.  **Set Read/Write Permissions**:
    *   Go to **Settings** -> **Actions** -> **General**.
    *   Scroll down to **Workflow permissions**, select **Read and write permissions**, and click **Save**.
5.  **Watch it run**:
    *   GitHub will run the script daily at 9:00 AM EST.
    *   You can also trigger it manually at any time by going to the **Actions** tab on your GitHub repository page and clicking **Run workflow**.
