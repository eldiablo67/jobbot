# Runs the job bot in a Linux box on your Mac. No Python needed on the Mac.
# The browser shows in a web page at http://localhost:6080/vnc.html
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    DISPLAY=:99 \
    DEBIAN_FRONTEND=noninteractive

# xvfb/x11vnc/novnc = the fake screen you see in the browser.
# libatomic1 = a small library the browser tool needs on newer Debian.
RUN apt-get update && apt-get install -y --no-install-recommends \
        xvfb x11vnc novnc websockify libatomic1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright --version \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

EXPOSE 6080

ENTRYPOINT ["bash", "/app/start.sh"]
