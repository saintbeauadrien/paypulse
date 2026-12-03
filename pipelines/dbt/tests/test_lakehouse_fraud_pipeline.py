from datetime import datetime, timedelta, timezone
from decimal import Decimal
import duckdb
import pandas as pd


def test_silver_deduplication_and_gold_fraud_detection(tmp_path):
    bronze_dir = tmp_path / "bronze" / "dt=2026-12-04"
    bronze_dir.mkdir(parents=True)

    base_time = datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc)

    records = [
        # Normal cross-border transfers (SGD, AUD, MYR)
        {
            "event_id": "evt_norm_1",
            "transfer_id": "tr_norm_1",
            "from_account": "acc_sg_alice",
            "to_account": "acc_id_budi",
            "amount": 250.00,
            "currency": "SGD",
            "merchant_category": "cross_border_remittance",
            "timestamp": base_time.isoformat(),
            "ingested_at": (base_time + timedelta(seconds=2)).isoformat(),
        },
        # Duplicate SQS delivery of evt_norm_1 (must be deduplicated in Silver)
        {
            "event_id": "evt_norm_1",
            "transfer_id": "tr_norm_1",
            "from_account": "acc_sg_alice",
            "to_account": "acc_id_budi",
            "amount": 250.00,
            "currency": "SGD",
            "merchant_category": "cross_border_remittance",
            "timestamp": base_time.isoformat(),
            "ingested_at": (base_time + timedelta(seconds=9)).isoformat(),
        },
        {
            "event_id": "evt_norm_2",
            "transfer_id": "tr_norm_2",
            "from_account": "acc_au_evan",
            "to_account": "acc_id_dina",
            "amount": 500.00,
            "currency": "AUD",
            "merchant_category": "ecommerce",
            "timestamp": (base_time + timedelta(minutes=1)).isoformat(),
            "ingested_at": (base_time + timedelta(minutes=1, seconds=2)).isoformat(),
        },
    ]

    # Inject 6 rapid high-value transfers from a compromised account within 3 minutes
    for idx in range(6):
        tx_time = base_time + timedelta(seconds=30 * idx)
        records.append(
            {
                "event_id": f"evt_fraud_{idx}",
                "transfer_id": f"tr_fraud_{idx}",
                "from_account": "acc_sg_compromised_99",
                "to_account": "acc_id_mule",
                "amount": 3200.00,
                "currency": "SGD",
                "merchant_category": "high_risk_crypto_offramp",
                "timestamp": tx_time.isoformat(),
                "ingested_at": (tx_time + timedelta(seconds=1)).isoformat(),
            }
        )

    parquet_path = bronze_dir / "batch_test.parquet"
    pd.DataFrame(records).to_parquet(parquet_path, index=False)

    con = duckdb.connect(":memory:")
    parquet_glob = str(tmp_path / "bronze" / "*" / "*.parquet")

    con.execute(
        f"""
        CREATE TABLE silver_clean_payments AS
        WITH ranked AS (
            SELECT
                event_id,
                transfer_id,
                from_account,
                to_account,
                CAST(amount AS DECIMAL(14, 2)) AS original_amount,
                UPPER(currency) AS currency,
                CASE UPPER(currency)
                    WHEN 'SGD' THEN CAST(amount AS DECIMAL(14, 2))
                    WHEN 'AUD' THEN ROUND(CAST(amount AS DECIMAL(14, 2)) * 0.88, 2)
                    WHEN 'MYR' THEN ROUND(CAST(amount AS DECIMAL(14, 2)) * 0.30, 2)
                    ELSE CAST(amount AS DECIMAL(14, 2))
                END AS amount_sgd,
                merchant_category,
                CAST(timestamp AS TIMESTAMPTZ) AS event_ts,
                ROW_NUMBER() OVER (
                    PARTITION BY event_id
                    ORDER BY CAST(ingested_at AS TIMESTAMPTZ) ASC
                ) AS row_num
            FROM read_parquet('{parquet_glob}', hive_partitioning = true)
        )
        SELECT * EXCLUDE (row_num)
        FROM ranked
        WHERE row_num = 1;
        """
    )

    # Assert deduplication worked (9 raw rows -> 8 unique events)
    total_silver = con.execute("SELECT COUNT(*) FROM silver_clean_payments").fetchone()[0]
    assert total_silver == 8

    # Assert AUD -> SGD FX normalization (500 AUD * 0.88 = 440.00 SGD)
    aud_converted = con.execute(
        "SELECT amount_sgd FROM silver_clean_payments WHERE event_id = 'evt_norm_2'"
    ).fetchone()[0]
    assert Decimal(str(aud_converted)) == Decimal("440.00")

    # Run Gold sliding-window fraud detection
    alerts = con.execute(
        """
        WITH windowed AS (
            SELECT
                event_id,
                from_account,
                amount_sgd,
                COUNT(*) OVER (
                    PARTITION BY from_account
                    ORDER BY event_ts
                    RANGE BETWEEN INTERVAL '10 minutes' PRECEDING AND CURRENT ROW
                ) AS tx_count_10m,
                SUM(amount_sgd) OVER (
                    PARTITION BY from_account
                    ORDER BY event_ts
                    RANGE BETWEEN INTERVAL '10 minutes' PRECEDING AND CURRENT ROW
                ) AS total_sgd_10m
            FROM silver_clean_payments
        )
        SELECT
            from_account,
            tx_count_10m,
            total_sgd_10m,
            CASE
                WHEN tx_count_10m >= 5 AND total_sgd_10m >= 10000 THEN 'CRITICAL'
                WHEN tx_count_10m >= 5 OR total_sgd_10m >= 10000 THEN 'HIGH'
                ELSE 'NORMAL'
            END AS risk_level
        FROM windowed
        WHERE tx_count_10m >= 5 OR total_sgd_10m >= 10000;
        """
    ).fetchall()

    # Only compromised account is flagged; zero false positives on normal users
    flagged_accounts = {row[0] for row in alerts}
    assert flagged_accounts == {"acc_sg_compromised_99"}
    assert any(row[3] == "CRITICAL" for row in alerts)