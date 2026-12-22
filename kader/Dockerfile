FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /
RUN pip install --no-cache-dir -r /requirements.txt
COPY app /app
# Klein model (ongeveer 230 kB) voor gezichtsherkenning op de Pi zelf. Zonder model werkt de app ook.
RUN python /app/model_ophalen.py
WORKDIR /app
CMD ["python", "-u", "main.py"]
