FROM python:3.11.14-slim-bookworm
WORKDIR /srv
COPY fila/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY fila/app ./app
RUN useradd --create-home --uid 1000 fila
USER fila
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
