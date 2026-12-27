FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    DISPLAY=:0 \
    RESOLUTION=1600x1000x24 \
    BLENDER_USER=blender

RUN apt-get update && apt-get install -y --no-install-recommends \
    blender xvfb x11vnc openbox novnc websockify dbus-x11 x11-utils \
    fonts-dejavu fonts-liberation ca-certificates tini curl procps \
    python3 python3-numpy libegl1 libgl1 libxrender1 libxext6 libxi6 libxfixes3 \
    && useradd --create-home --shell /bin/bash ${BLENDER_USER} \
    && mkdir -p /workspace /home/${BLENDER_USER}/.config/blender \
    && chown -R ${BLENDER_USER}:${BLENDER_USER} /workspace /home/${BLENDER_USER} \
    && rm -rf /var/lib/apt/lists/*

COPY start-desktop.sh /usr/local/bin/start-desktop
RUN chmod 0755 /usr/local/bin/start-desktop

WORKDIR /workspace
EXPOSE 6080
HEALTHCHECK --interval=20s --timeout=5s --start-period=45s --retries=3 \
  CMD curl -fsS http://127.0.0.1:6080/vnc.html >/dev/null || exit 1
ENTRYPOINT ["/usr/bin/tini","--","/usr/local/bin/start-desktop"]
