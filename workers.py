import boto3
from botocore.config import Config
import fitz
import pytesseract
from PIL import Image
from io import BytesIO
from docx import Document
import pandas as pd
from datetime import datetime
import re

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


def extract_names(text):
    customer_name = ""
    beneficiary_name = ""

    # Improved regex to handle potential newlines and different separators
    # We look for Petitioner Name or Customer Name followed by colon or dash or just space
    customer_match = re.search(r"(?:petitioner|customer)\s*name\s*[:\-]?\s*([^\n\r]+)", text, re.IGNORECASE)
    if customer_match:
        customer_name = customer_match.group(1).strip()

    # look for beneficiary name
    beneficiary_match = re.search(r"beneficiary\s*name\s*[:\-]?\s*([^\n\r]+)", text, re.IGNORECASE)
    if beneficiary_match:
        beneficiary_name = beneficiary_match.group(1).strip()

    return customer_name, beneficiary_name


def parse_key_metadata(key):
    # structure: year/month/category/petition no./filename
    parts = key.split("/")
    metadata = {
        "year": "",
        "month": "",
        "category": "",
        "petition_no": ""
    }

    if len(parts) >= 5:
        metadata["year"] = parts[0]
        metadata["month"] = parts[1]
        metadata["category"] = parts[2]
        metadata["petition_no"] = parts[3]

    return metadata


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

    key_metadata = parse_key_metadata(key)

    docs = []

    if ext == "pdf":
        # Extract names from the first few pages to be consistent across the document
        all_text_start = " ".join([p["content"] for p in extracted[:3]])
        doc_customer_name, doc_beneficiary_name = extract_names(all_text_start)

        for page_data in extracted:
            # Fallback to page-specific extraction if not found in the beginning
            p_cust, p_bene = extract_names(page_data["content"])

            customer_name = doc_customer_name or p_cust
            beneficiary_name = doc_beneficiary_name or p_bene

            doc_source = {
                "content": page_data["content"],
                "filename": key,
                "bucket": bucket_name,
                "filetype": "pdf",
                "page": page_data["page"],
                "indexed_at": datetime.utcnow().isoformat(),
                "customer_name": customer_name,
                "beneficiary_name": beneficiary_name
            }
            doc_source.update(key_metadata)

            docs.append({
                "_index": INDEX_NAME,
                "_id": f"{bucket_name}_{key}_page_{page_data['page']}",
                "_source": doc_source
            })
    else:
        customer_name, beneficiary_name = extract_names(extracted)

        doc_source = {
            "content": extracted,
            "filename": key,
            "bucket": bucket_name,
            "filetype": ext,
            "indexed_at": datetime.utcnow().isoformat(),
            "customer_name": customer_name,
            "beneficiary_name": beneficiary_name
        }
        doc_source.update(key_metadata)

        docs.append({
            "_index": INDEX_NAME,
            "_id": f"{bucket_name}_{key}",
            "_source": doc_source
        })

    return docs
