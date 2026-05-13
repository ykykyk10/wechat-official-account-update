#!/bin/bash
# Install Docker Engine and Docker Compose on Ubuntu/Debian

set -e

# --- Update package list and install prerequisites ---
apt-get update && apt-get install -y \
    ca-certificates \
    curl \
    gnupg \
    lsb-release

# --- Add Docker's official GPG key ---
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
chmod 644 /etc/apt/keyrings/docker.gpg # Allow apt-get to read this key

# --- Set up the repository ---
# Detect OS details (assuming Debian/Ubuntu based)
OS=$(lsb_release -si | tr "[:upper:]" "[:lower:]")
ARCH=$(dpkg --print-architecture)

echo "deb [arch=$ARCH signed-by=/etc/apt/keyrings/docker.gpg] https://$OS.docker.com stable main" | tee /etc/apt/sources.list.d/docker.list

# --- Install Docker Engine ---
apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-ce-rootless-extras docker-compose-plugin

# --- Add current user to the docker group (if running as non-root) ---
# This is often necessary for docker-compose to work without sudo
# NOTE: In Dockerfiles, this is less common as root is typical. If running this script outside Docker,
# you might need to adjust USER or run this part manually.
# usermod -aG docker $USER # Uncomment and adjust $USER if needed

# --- Docker Compose Plugin is installed with docker-ce ---
# The plugin provides `docker compose ...` functionality

echo "Docker and Docker Compose installed successfully."
