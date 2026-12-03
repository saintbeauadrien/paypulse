import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal

import boto3
import redis
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .database import LedgerEntry, OutboxEvent, SessionLocal, init_db

REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
SQS_QUEUE_URL = os.getenv(
    "SQS_QUEUE_URL",
    "http://sqs.ap-southeast-1.localhost.localstack.cloud:4566/000000000000/paypulse-dev-payment-events",
)
USE_LOCALSTACK = os.getenv("USE_LOCALSTACK", "true").lower() == "true"

redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)

sqs_client = boto3.client(
    "sqs",
    region_name=os.getenv("AWS_REGION", "ap-southeast-1"),
    endpoint_url="http://127.0.0.1:4566" if USE_LOCALSTACK else None,
    aws_access_key_id="test" if USE_LOCALSTACK else None,
    aws_secret_access_key="test" if USE_LOCALSTACK else None,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="PayPulse Payment & Ledger API", version="1.0.0", lifespan=lifespan)


class TransferRequest(BaseModel):
    from_account: str = Field(..., examples=["acc_sg_alice"])
    to_account: str = Field(..., examples=["acc_id_budi"])
    amount: Decimal = Field(..., gt=0, examples=[250.00])
    currency: str = Field(..., min_length=3, max_length=3, examples=["SGD"])
    merchant_category: str = Field(default="cross_border_remittance")


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "paypulse-api"}


@app.post("/transfers")
def create_transfer(
    req: TransferRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    if req.from_account == req.to_account:
        raise HTTPException(status_code=400, detail="Source and destination accounts must differ")

    cache_key = f"idem:{idempotency_key}"

    # 1. Cek Redis: kalau Idempotency-Key sudah pernah dipakai, balikin response lama
    cached = redis_client.get(cache_key)
    if cached:
        data = json.loads(cached)
        data["idempotent_replay"] = True
        return data

    transfer_id = f"txn_{uuid.uuid4().hex[:12]}"
    event_id = f"evt_{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()
    currency_code = req.currency.upper()

    event_payload = {
        "event_id": event_id,
        "transfer_id": transfer_id,
        "from_account": req.from_account,
        "to_account": req.to_account,
        "amount": float(req.amount),
        "currency": currency_code,
        "merchant_category": req.merchant_category,
        "timestamp": now_iso,
    }

    # 2. ACID Double-Entry Transaction di PostgreSQL
    with SessionLocal() as db, db.begin():
        debit_entry = LedgerEntry(
            transfer_id=transfer_id,
            account_id=req.from_account,
            entry_type="DEBIT",
            amount=-req.amount,
            currency=currency_code,
        )
        credit_entry = LedgerEntry(
            transfer_id=transfer_id,
            account_id=req.to_account,
            entry_type="CREDIT",
            amount=req.amount,
            currency=currency_code,
        )
        outbox = OutboxEvent(
            event_id=event_id,
            payload=json.dumps(event_payload),
            published=False,
        )
        db.add_all([debit_entry, credit_entry, outbox])

    # 3. Kirim event ke SQS (LocalStack / AWS)
    sqs_client.send_message(
        QueueUrl=SQS_QUEUE_URL,
        MessageBody=json.dumps(event_payload),
    )

    with SessionLocal() as db, db.begin():
        record = db.execute(
            select(OutboxEvent).where(OutboxEvent.event_id == event_id)
        ).scalar_one()
        record.published = True

    response_data = {
        "status": "SETTLED",
        "transfer_id": transfer_id,
        "from_account": req.from_account,
        "to_account": req.to_account,
        "amount": float(req.amount),
        "currency": currency_code,
        "idempotent_replay": False,
        "timestamp": now_iso,
    }

    # 4. Simpan ke Redis selama 24 jam
    redis_client.setex(cache_key, 86400, json.dumps(response_data))
    return response_data


@app.get("/accounts/{account_id}/balance")
def get_account_balance(account_id: str):
    with SessionLocal() as db:
        total = db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
                LedgerEntry.account_id == account_id
            )
        ).scalar_one()
    return {"account_id": account_id, "net_balance": float(total)}