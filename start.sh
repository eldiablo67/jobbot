#!/bin/bash
# Start a fake screen, a VNC server, and a web viewer. Then run the bot.
set -e

# Send the screen tools' log lines to a file, so they do not mix with the questions.
Xvfb :99 -screen 0 1280x900x24 >/tmp/xvfb.log 2>&1 &
sleep 1

x11vnc -display :99 -forever -shared -nopw -rfbport 5900 -quiet >/tmp/x11vnc.log 2>&1 &
websockify --web=/usr/share/novnc 6080 localhost:5900 >/tmp/novnc.log 2>&1 &

echo ""
echo ">>> Open this in your Mac browser to see the bot's screen:"
echo ">>>   http://localhost:6080/vnc.html"
echo ""

exec python graph_bot.py
