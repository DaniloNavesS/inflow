FROM python:3.11.14-slim-bookworm
WORKDIR /app
COPY painel/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY painel/ ./
RUN useradd --create-home --uid 1000 painel
USER painel
ENV STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
# Plataformas de deploy (Render, Railway, Fly.io) informam a porta em PORT; localmente vale 8501.
ENV PORT=8501
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/_stcore/health', timeout=4)"
CMD ["sh", "-c", "exec streamlit run app.py --server.address=0.0.0.0 --server.port=${PORT} --server.headless=true"]
