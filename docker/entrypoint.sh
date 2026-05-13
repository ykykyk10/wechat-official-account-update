#!/bin/bash
set -euo pipefail

XVFB_LOCK=/tmp/.X99-lock

# Start Xvfb
/usr/bin/Xvfb :99 -screen 0 1280x1024x24 -nolisten tcp -nolisten local </dev/null &> /dev/null &
Xvfb_PID=$!

# Export display
export DISPLAY=:99

# Trap signals to kill Xvfb on exit
trap "kill $Xvfb_PID" EXIT

# Execute the command passed to the entrypoint
exec "$@"
