import boto3
from botocore.config import Config
import fitz
import pytesseract
from PIL import Image
from io import BytesIO
from docx import Document
import pandas as pd
from datetime import datetime

INDEX_NAME = "documents"

# create S3 client inside worker (thread-safe)
s3 = boto3.client("s3", config=Config(max_pool_connections=50))


def preprocess_image(img):
    img = img.convert("L")

    if img.width > 1000:
        img = img.resize((img.width // 2, img.height // 2))

    return img


def run_ocr(img):
    img = preprocess_image(img)

    return pytesseract.image_to_string(
        img,
        config="--oem 3 --psm 6"
    )


def extract_text(file_bytes, ext):

    if ext == "txt":
        return file_bytes.decode("utf-8", errors="ignore")

    if ext == "docx":
        doc = Document(BytesIO(file_bytes))
        return "\n".join([p.text for p in doc.paragraphs])

    if ext in ["xls", "xlsx"]:
        df = pd.read_excel(BytesIO(file_bytes), sheet_name=None)
        text = ""
        for sheet in df.values():
            text += sheet.astype(str).to_string()
        return text

    if ext == "pdf":
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        page_docs = []

        for page_number, page in enumerate(doc, start=1):
            text = page.get_text()

            if text and len(text.strip()) > 50:
                page_docs.append({
                    "page": page_number,
                    "content": text
                })
            else:
                pix = page.get_pixmap(dpi=100)
                img = Image.open(BytesIO(pix.tobytes()))
                ocr_text = run_ocr(img)

                if ocr_text.strip():
                    page_docs.append({
                        "page": page_number,
                        "content": ocr_text
                    })

        return page_docs

    if ext in ["png", "jpg", "jpeg"]:
        img = Image.open(BytesIO(file_bytes))
        return run_ocr(img)

    return ""


def process_file(task):
    bucket_name, key = task

    ext = key.split(".")[-1].lower()

    try:
        obj = s3.get_object(Bucket=bucket_name, Key=key)
        file_bytes = obj["Body"].read()
    except Exception as e:
        print(f"Error fetching {key}: {e}")
        return None

    extracted = extract_text(file_bytes, ext)

    if not extracted:
        return None

    docs = []

    if ext == "pdf":
        for page_data in extracted:
            docs.append({
                "_index": INDEX_NAME,
                "_id": f"{bucket_name}_{key}_page_{page_data['page']}",
                "_source": {
                    "content": page_data["content"],
                    "filename": key,
                    "bucket": bucket_name,
                    "filetype": "pdf",
                    "page": page_data["page"],
                    "indexed_at": datetime.utcnow().isoformat()
                }
            })
    else:
        docs.append({
            "_index": INDEX_NAME,
            "_id": f"{bucket_name}_{key}",
            "_source": {
                "content": extracted,
                "filename": key,
                "bucket": bucket_name,
                "filetype": ext,
                "indexed_at": datetime.utcnow().isoformat()
            }
        })

    return docs
