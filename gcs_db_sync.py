import os
import sys
import subprocess
import argparse

try:
    from google.cloud import storage
except ImportError:
    # Auto-install google-cloud-storage if missing
    subprocess.check_call([sys.executable, "-m", "pip", "install", "google-cloud-storage"])
    from google.cloud import storage

def download_db_from_gcs(bucket_name, source_blob_name, destination_file_name):
    """
    Downloads outreach.db from a Google Cloud Storage bucket.
    """
    print(f"Downloading database from GCS bucket '{bucket_name}'...")
    try:
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(source_blob_name)
        
        if blob.exists():
            blob.download_to_filename(destination_file_name)
            print(f"Successfully downloaded database to {destination_file_name}")
            return True
        else:
            print("Database file does not exist in GCS yet. A new one will be created and uploaded.")
            return False
    except Exception as e:
        print(f"Error downloading from GCS: {e}")
        print("Continuing with a local database...")
        return False

def upload_db_to_gcs(bucket_name, source_file_name, destination_blob_name):
    """
    Uploads outreach.db back to the Google Cloud Storage bucket to persist state.
    """
    print(f"Uploading updated database to GCS bucket '{bucket_name}'...")
    try:
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(destination_blob_name)
        
        blob.upload_from_filename(source_file_name)
        print("Database uploaded successfully to persist campaign state.")
        return True
    except Exception as e:
        print(f"Error uploading to GCS: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description="Wrapper to sync SQLite database with Google Cloud Storage for serverless persistence.")
    parser.add_argument("--bucket", required=True, help="Name of your GCS bucket")
    parser.add_argument("--db", default="outreach.db", help="Local database path")
    parser.add_argument("--script", default="send_emails.py", help="Python script to run (e.g., send_emails.py or run_pipeline_free.py)")
    
    # Capture all remaining arguments to pass to the target script
    args, unknown = parser.parse_known_args()

    bucket_name = args.bucket
    db_file = args.db
    script_to_run = args.script
    
    # Step 1: Sync down
    download_db_from_gcs(bucket_name, db_file, db_file)
    
    # Step 2: Execute the targeted script
    cmd = [sys.executable, script_to_run, "--db", db_file] + unknown
    print(f"Running pipeline command: {' '.join(cmd)}")
    
    return_code = subprocess.call(cmd)
    
    # Step 3: Sync back up to save state (only if script succeeded or database was updated)
    if os.path.exists(db_file):
        upload_db_to_gcs(bucket_name, db_file, db_file)
        
    sys.exit(return_code)

if __name__ == "__main__":
    main()
