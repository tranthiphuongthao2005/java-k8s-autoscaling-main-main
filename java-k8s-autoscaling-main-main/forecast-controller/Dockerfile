FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .
COPY forecast.py .

USER 10001:10001
ENTRYPOINT ["python", "-u", "main.py"]
