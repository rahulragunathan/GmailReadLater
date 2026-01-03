#!/bin/bash
# Gmail Read Later - Service Status
# Check if the server is running

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST_NAME="com.gmail-readlater.plist"
PORT="${PORT:-5000}"

echo "Gmail Read Later - Service Status"
echo "=================================="
echo ""

# Check launchd service
if launchctl list | grep -q "com.gmail-readlater"; then
    echo "Service: Running (launchd)"
    PID=$(launchctl list | grep "com.gmail-readlater" | awk '{print $1}')
    if [ "$PID" != "-" ]; then
        echo "PID: $PID"
    fi
else
    echo "Service: Not running"
fi

# Check if server is responding
echo ""
if curl -s "http://127.0.0.1:$PORT" > /dev/null 2>&1; then
    echo "Server: Responding at http://127.0.0.1:$PORT"
else
    echo "Server: Not responding"
fi

# Show recent logs
echo ""
echo "Recent logs:"
echo "------------"
if [ -f "$APP_DIR/logs/server.log" ]; then
    tail -5 "$APP_DIR/logs/server.log"
else
    echo "(no logs yet)"
fi
