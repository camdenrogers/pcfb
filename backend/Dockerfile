FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

EXPOSE 8000
# Fault injection for demos (Operability Factory): inactive outside test.
COPY opfactory_faults.py ./
ENV OPFACTORY_APP=app.main:app OPFACTORY_FAULTS_PATH=/api/__opfactory/faults OPFACTORY_FAULTS_ENVIRONMENTS=test
CMD ["opentelemetry-instrument", "uvicorn", "opfactory_faults:app", "--host", "0.0.0.0", "--port", "8000"]
