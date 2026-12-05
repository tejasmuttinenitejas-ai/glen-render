FROM mcr.microsoft.com/playwright/python:v1.48.0-jammy
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
 && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
 && apt-get install -y --no-install-recommends nodejs libreoffice-impress libreoffice-writer libreoffice-calc \
    poppler-utils fonts-liberation fonts-noto-core fonts-noto-color-emoji fonts-noto-extra \
 && rm -rf /var/lib/apt/lists/*
RUN npm i -g pptxgenjs docx jszip
RUN pip install --no-cache-dir fastapi uvicorn python-pptx python-docx openpyxl pypdf reportlab pymupdf pillow lxml
WORKDIR /app
COPY main.py .
CMD ["sh","-c","uvicorn main:app --host 0.0.0.0 --port ${PORT:-10000}"]
