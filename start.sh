#!/bin/bash

# 1. Exit immediately if a command exits with a non-zero status
set -e

# 2. Start the Celery Worker in the background
# Note: We don't use -P solo on Azure Linux; the default prefork is better.
echo "Starting Celery Worker..."
celery -A celery_worker.celery worker --loglevel=info &

# 3. Start Celery Beat in the background
echo "Starting Celery Beat..."
celery -A celery_worker.celery beat --loglevel=info &

# 4. Start the Flask app using Gunicorn in the foreground
# Azure App Service listens on port 8000 by default or $PORT
echo "Starting Gunicorn..."
gunicorn --bind=0.0.0.0:${PORT:-8000} --timeout 600 run:app