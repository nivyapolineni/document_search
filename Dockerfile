FROM python:3.10

WORKDIR /app

RUN apt update && \
    apt install -y tesseract-ocr poppler-utils curl && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN chmod +x entrypoint.sh

EXPOSE 5000


