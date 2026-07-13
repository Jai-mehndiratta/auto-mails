# B2B Lead Generation & Automated Outreach System

This project is a fully automated, free B2B lead generation and email outreach pipeline. It retrieves local businesses using the Google Places API, scrapes their websites for public contact emails, handles incoming unsubscribe requests to remain compliant, and dispatches rate-limited, personalized emails.

---

## Project Structure

*   `run_pipeline_free.py`: Orchestrates the entire manual pipeline.
*   `replenish_queue.py`: Checks if the queue has enough leads for 3 days of buffer. If low, it automatically scrapes a new city/niche and updates the database.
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

## 2. Dynamic Warmup & Auto-Replenishment (100% Hands-Free)
The sending limit is calculated dynamically to protect your Gmail reputation:
*   **Day 1**: Limits delivery to **5 emails**.
*   **Daily Step**: Increases the daily cap by **2 emails** every day.
*   **Maximum Limit**: Caps automatically at **45 emails/day**. 

### How Auto-Replenish Works:
Before sending emails each day, the runner calls `replenish_queue.py`:
1.  It calculates the daily limit (e.g. 45/day) and counts the remaining pending leads with emails in the database.
2.  If the count is less than **3 days of sending buffer** (e.g., `< 135 leads`), the script automatically picks an unsearched city/niche combination (e.g. `Locksmiths in Toronto, ON` or `Plumbers in Houston, TX`).
3.  It fetches the leads, imports them, crawls their websites for emails, and appends them to your queue.
4.  It tracks which queries have been completed in the `searched_queries` table to ensure it always targets fresh leads and never repeats.

---

## 3. How to Bulk Ingest Leads (Backlog Building)
To manually pre-populate your database with a massive list of leads:
```powershell
$env:GOOGLE_PLACES_API_KEY="your_places_api_key"
python bulk_populate_leads.py
```

---

## 4. Deploying via GitHub Actions (Zero-Laptop Setup)

### Steps:
1.  **Upload the Project**: Push all files in this folder to your private repository.
2.  **Add Secrets**: Go to **Settings** -> **Secrets and variables** -> **Actions** -> **New repository secret**:
    *   `GOOGLE_PLACES_API_KEY`: Your Google Places API key.
    *   `SMTP_USER`: `mendiratta.jai12@gmail.com`
    *   `SMTP_PASSWORD`: `iaaq jlqr zgow xsbe`
3.  **Set Read/Write Permissions**:
    *   Go to **Settings** -> **Actions** -> **General**.
    *   Scroll down to **Workflow permissions**, select **Read and write permissions**, and click **Save**.
4.  **Watch it run**:
    *   GitHub will run the script daily at 9:00 AM EST, automatically sending emails and checking/replenishing the queue.
