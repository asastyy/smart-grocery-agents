FROM python:3.11-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 GROCERY_STATE_DB=/app/state/households.sqlite3
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY .streamlit/ .streamlit/
COPY src/ src/
COPY data/ data/
COPY examples/ examples/
COPY fixtures/ fixtures/
COPY scripts/ scripts/
RUN useradd --create-home appuser && mkdir -p /app/outputs /app/state && chown appuser:appuser /app/outputs /app/state
USER appuser
EXPOSE 8501
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=2)"
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--browser.gatherUsageStats=false"]
