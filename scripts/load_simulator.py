import json
import random
import time
import urllib.error
import urllib.request
import uuid

API_URL = "http://127.0.0.1:8000/transfers"

SENDERS = [
    ("acc_sg_alice", "SGD"),
    ("acc_sg_charlie", "SGD"),
    ("acc_au_evan", "AUD"),
    ("acc_au_grace", "AUD"),
    ("acc_my_farah", "MYR"),
]
RECIPIENTS = ["acc_id_budi", "acc_id_dina", "acc_id_fajar", "acc_id_gita", "acc_id_hendra"]
CATEGORIES = ["cross_border_remittance", "ecommerce", "travel_booking", "saas_subscription"]


def send_transfer(payload: dict, idempotency_key: str) -> dict:
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": idempotency_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_simulation() -> None:
    print("=== [1/3] Streaming 40 Normal Cross-Border Payments ===")
    reusable_key = None
    reusable_payload = None

    for i in range(1, 41):
        sender, currency = random.choice(SENDERS)
        recipient = random.choice(RECIPIENTS)
        payload = {
            "from_account": sender,
            "to_account": recipient,
            "amount": round(random.uniform(45.0, 750.0), 2),
            "currency": currency,
            "merchant_category": random.choice(CATEGORIES),
        }
        idem_key = f"sim-norm-{uuid.uuid4().hex[:10]}"
        res = send_transfer(payload, idem_key)

        if i == 10:
            reusable_key = idem_key
            reusable_payload = payload

        if i % 10 == 0:
            print(f"  -> {i}/40 settled (latest: {res['transfer_id']} | {payload['amount']} {currency})")
        time.sleep(0.05)

    print("\n=== [2/3] Simulating 3 Network Lag Retries (Redis Idempotency Check) ===")
    for attempt in range(1, 4):
        res = send_transfer(reusable_payload, reusable_key)
        print(
            f"  -> Retry #{attempt} | transfer_id={res['transfer_id']} | idempotent_replay={res['idempotent_replay']}"
        )

    print("\n=== [3/3] Injecting Velocity Fraud Spike (Compromised Account Burst) ===")
    fraud_account = "acc_sg_compromised_99"
    for burst in range(1, 13):
        payload = {
            "from_account": fraud_account,
            "to_account": random.choice(RECIPIENTS),
            "amount": round(random.uniform(2800.0, 4950.0), 2),
            "currency": "SGD",
            "merchant_category": "high_risk_crypto_offramp",
        }
        res = send_transfer(payload, f"sim-fraud-{uuid.uuid4().hex[:10]}")
        print(
            f"  -> [ALERT TRAFFIC] Burst #{burst}/12 | {fraud_account} -> {payload['to_account']} | SGD {payload['amount']}"
        )
        time.sleep(0.03)

    print("\n[Simulation Complete] 52 unique transfers + 3 duplicate retries processed.")


if __name__ == "__main__":
    try:
        run_simulation()
    except urllib.error.URLError as exc:
        print(f"[Error] Cannot reach FastAPI at {API_URL}. Make sure uvicorn is running in Tab 2.\nDetails: {exc}")