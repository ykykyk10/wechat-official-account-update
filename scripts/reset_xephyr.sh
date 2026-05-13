#!/bin/bash

echo "Resetting Xephyr environment..."

# Force kill all chromium, chrome, and Xephyr processes
echo "Killing Chromium, Chrome, and Xephyr processes..."
pkill -9 -f chromium
pkill -9 -f chrome
pkill -9 -f Xephyr

# Remove the X server lock file
echo "Removing X99 lock file..."
rm -f /tmp/.X99-lock

# Start Xephyr
echo "Starting Xephyr on :99..."
Xephyr :99 -screen 1280x900 -ac -br -reset &

echo "Xephyr environment reset complete."
