import os
from opensearchpy import OpenSearch, helpers
import boto3
from botocore.config import Config
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
from workers import process_file

INDEX_NAME = "documents"

client = OpenSearch(
    hosts=[{"host": "opensearch", "port": 9200}],
    use_ssl=False,
    verify_certs=False,
    timeout=60
)

s3 = boto3.client("s3", config=Config(max_pool_connections=50))


def create_index():
    if not client.indices.exists(index=INDEX_NAME):
        client.indices.create(
            index=INDEX_NAME,
            body={
                "settings": {
                    "refresh_interval": "-1"
                },
                "mappings": {
                    "properties": {
                        "content": {"type": "text"},
                        "filename": {"type": "keyword"},
                        "filetype": {"type": "keyword"},
                        "bucket": {"type": "keyword"},
                        "page": {"type": "integer"},
                        "year": {"type": "keyword"},
                        "month": {"type": "keyword"},
                        "category": {"type": "keyword"},
                        "petition_no": {"type": "keyword"},
                        "customer_name": {"type": "text"},
                        "beneficiary_name": {"type": "text"}
                    }
                }
            }
        )


def generate_tasks():
    buckets = s3.list_buckets()

    for bucket in buckets["Buckets"]:
        bucket_name = bucket["Name"]

        paginator = s3.get_paginator("list_objects_v2")

        for page in paginator.paginate(Bucket=bucket_name):
            for obj in page.get("Contents", []):
                key = obj["Key"]

                if key.endswith("/"):
                    continue

                if not key.lower().endswith((
                    ".pdf", ".docx", ".txt",
                    ".png", ".jpg", ".jpeg", ".xlsx"
                )):
                    continue

                yield (bucket_name, key)


def fetch_file(task):
    bucket, key = task
    obj = s3.get_object(Bucket=bucket, Key=key)
    return (bucket, key, obj["Body"].read())


def generate_docs():
    tasks = list(generate_tasks())

    with ThreadPoolExecutor(max_workers=10) as tpool:
        file_data_iter = tpool.map(fetch_file, tasks)

        worker_count = min(4, os.cpu_count() or 4)

        with ProcessPoolExecutor(max_workers=worker_count) as ppool:
            for result in ppool.map(process_file, file_data_iter, chunksize=10):
                if not result:
                    continue
                for doc in result:
                    yield doc


def bulk_index():
    create_index()

    helpers.bulk(
        client,
        generate_docs(),
        chunk_size=500,
        request_timeout=120
    )

    client.indices.put_settings(
        index=INDEX_NAME,
        body={"refresh_interval": "1s"}
    )

    print("Indexing complete.")


if __name__ == "__main__":
    bulk_index()
