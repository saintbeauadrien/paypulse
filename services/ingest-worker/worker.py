import io
import json
import os
import time
import uuid
from datetime import datetime, timezone

import boto3
import pandas as pd

USE_LOCALSTACK = os.getenv("USE_LOCALSTACK", "true").lower() == "true"
AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-1")
ENDPOINT_URL = "http://127.0.0.1:4566" if USE_LOCALSTACK else None

boto_kwargs = {
    "region_name": AWS_REGION,
    "endpoint_url": ENDPOINT_URL,
}
if USE_LOCALSTACK:
    boto_kwargs["aws_access_key_id"] = "test"
    boto_kwargs["aws_secret_access_key"] = "test"

sqs = boto3.client("sqs", **boto_kwargs)
s3 = boto3.client("s3", **boto_kwargs)


def get_lakehouse_bucket() -> str:
    buckets = s3.list_buckets().get("Buckets", [])
    for b in buckets:
        if b["Name"].startswith("paypulse-") and "lakehouse" in b["Name"]:
            return b["Name"]
    raise RuntimeError("Lakehouse S3 bucket not found. Run Terraform apply first.")


def get_payment_queue_url() -> str:
    resp = sqs.get_queue_url(QueueName="paypulse-dev-payment-events")
    return resp["QueueUrl"]


def flush_batch_to_s3(bucket_name: str, events: list[dict]) -> str:
    df = pd.DataFrame(events)
    df["ingested_at"] = datetime.now(timezone.utc).isoformat()

    partition_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    file_id = uuid.uuid4().hex[:10]
    s3_key = f"bronze/dt={partition_date}/events_{file_id}.parquet"

    parquet_buffer = io.BytesIO()
    df.to_parquet(parquet_buffer, engine="pyarrow", index=False)
    parquet_buffer.seek(0)

    s3.put_object(
        Bucket=bucket_name,
        Key=s3_key,
        Body=parquet_buffer.getvalue(),
        ContentType="application/octet-stream",
    )
    return s3_key


def run_worker(poll_seconds: int = 5) -> None:
    bucket_name = get_lakehouse_bucket()
    queue_url = get_payment_queue_url()
    print(f"[Worker Ready] Listening to SQS -> Writing Parquet to s3://{bucket_name}/bronze/")

    while True:
        response = sqs.receive_message(
            QueueUrl=queue_url,
            MaxNumberOfMessages=10,
            WaitTimeSeconds=poll_seconds,
        )
        messages = response.get("Messages", [])

        if not messages:
            print("No new messages in queue. Waiting...")
            continue

        parsed_events = []
        entries_to_delete = []

        for msg in messages:
            body = json.loads(msg["Body"])
            parsed_events.append(body)
            entries_to_delete.append(
                {"Id": msg["MessageId"], "ReceiptHandle": msg["ReceiptHandle"]}
            )

        s3_key = flush_batch_to_s3(bucket_name, parsed_events)
        sqs.delete_message_batch(QueueUrl=queue_url, Entries=entries_to_delete)
        print(f"[Ingested] {len(parsed_events)} event(s) -> s3://{bucket_name}/{s3_key}")


if __name__ == "__main__":
    run_worker()