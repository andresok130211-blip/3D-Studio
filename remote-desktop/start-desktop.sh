#!/usr/bin/env bash
set -Eeuo pipefail

: "${DISPLAY:=:0}"
: "${RESOLUTION:=1600x1000x24}"
: "${BLENDER_USER:=blender}"

mkdir -p /workspace "$(dirname "/home/${BLENDER_USER}/.config/blender")"
chown -R "${BLENDER_USER}:${BLENDER_USER}" /workspace /home/${BLENDER_USER}

# Keep the desktop and VNC server inside the container network. The Caddy
# reverse proxy is the only published entry point and enforces HTTPS + login.
Xvfb "${DISPLAY}" -screen 0 "${RESOLUTION}" -ac +extension GLX +render -noreset &
XVFB_PID=$!
trap 'kill "${BLENDER_PID:-}" "${OPENBOX_PID:-}" "${VNC_PID:-}" "${NOVNC_PID:-}" "${XVFB_PID:-}" 2>/dev/null || true' EXIT

for _ in $(seq 1 40); do
  if xdpyinfo -display "${DISPLAY}" >/dev/null 2>&1; then break; fi
  sleep 0.25
done
xdpyinfo -display "${DISPLAY}" >/dev/null 2>&1 || { echo "X display failed to start"; exit 1; }

dbus-run-session -- openbox-session &
OPENBOX_PID=$!
sleep 1

runuser -u "${BLENDER_USER}" -- env DISPLAY="${DISPLAY}" blender --factory-startup &
BLENDER_PID=$!

x11vnc -display "${DISPLAY}" -forever -shared -nopw -listen 0.0.0.0 -rfbport 5900 &
VNC_PID=$!

websockify --web=/usr/share/novnc 6080 127.0.0.1:5900 &
NOVNC_PID=$!

echo "Blender desktop ready. Open /vnc.html?autoconnect=true&resize=remote&path=websockify behind the authenticated HTTPS proxy."
wait -n "${BLENDER_PID}" "${XVFB_PID}" "${NOVNC_PID}"
echo "A core desktop process exited; stopping the container."
exit 1
