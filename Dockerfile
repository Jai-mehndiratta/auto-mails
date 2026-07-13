# Use official Python lightweight image
FROM python:3.11-slim

# Prevent Python from writing .pyc files and enable unbuffered logging
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Install system dependencies if any (none required for requests/BS4)
# Copy python requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy all project scripts and files
COPY . .

# Set dynamic environment variable defaults
ENV GOOGLE_PLACES_API_KEY=""
ENV SMTP_USER=""
ENV SMTP_PASSWORD=""
ENV GCS_BUCKET_NAME=""

# Run command triggers the GCS-sync wrapper executing the pipeline
ENTRYPOINT ["python", "gcs_db_sync.py"]
