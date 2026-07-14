import csv
import sqlite3
import os
import argparse

def import_csv_to_db(csv_path, db_path="outreach.db"):
    """
    Imports companies from a CSV file into the SQLite database.
    If the email column is missing, it will initialize it as empty so you can fill it later.
    """
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    imported_count = 0
    skipped_count = 0

    with open(csv_path, mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        
        # Check if email is in the header
        has_email = 'Email' in reader.fieldnames if reader.fieldnames else False
        
        for row in reader:
            name = row.get('Name')
            address = row.get('Address', '')
            website = row.get('Website', '')
            phone = row.get('Phone', '')
            email = row.get('Email', None) if has_email else None
            
            # Clean email string
            if email:
                email = email.strip().lower()
                if not email or email == 'n/a':
                    email = None

            try:
                # Insert lead. If the name already exists, we skip it to prevent duplicates
                cursor.execute("""
                INSERT INTO leads (name, address, website, phone, email, status)
                VALUES (?, ?, ?, ?, ?, 'pending')
                """, (name, address, website, phone, email))
                imported_count += 1
            except sqlite3.IntegrityError:
                # Triggers if the email is a duplicate or if uniqueness constraint fails
                skipped_count += 1

    conn.commit()
    conn.close()
    
    print(f"Import complete: {imported_count} new leads added, {skipped_count} skipped (already exist).")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import leads from CSV to database.")
    parser.add_argument("--csv", required=True, help="Path to the leads CSV file")
    parser.add_argument("--db", default="outreach.db", help="Path to the SQLite database")
    args = parser.parse_args()
    
    import_csv_to_db(args.csv, args.db)
