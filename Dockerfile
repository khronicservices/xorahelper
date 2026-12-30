FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python -m compileall -q . && python -c "from pathlib import Path; required='main.py dashboard.py social.py branding.py webhooks.py message_audit.py log_format.py verification.py defaults.py store.py static/index.html static/style.css static/app.js static/logo.png static/banner.png content/player-requirements.txt'.split(); missing=[p for p in required if not Path(p).is_file()]; assert not missing, 'Missing deployment files: '+', '.join(missing)"
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data
CMD ["python","main.py"]
