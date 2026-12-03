WITH windowed_activity AS (
    SELECT
        event_id,
        transfer_id,
        from_account,
        to_account,
        currency,
        original_amount,
        amount_sgd,
        merchant_category,
        event_ts,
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
    FROM {{ ref('silver_clean_payments') }}
)

SELECT
    event_id,
    transfer_id,
    from_account,
    to_account,
    currency,
    original_amount,
    amount_sgd,
    merchant_category,
    event_ts,
    tx_count_10m,
    ROUND(total_sgd_10m, 2) AS total_sgd_10m,
    CASE
        WHEN tx_count_10m >= 5 AND total_sgd_10m >= 10000 THEN 'CRITICAL'
        WHEN tx_count_10m >= 5 OR total_sgd_10m >= 10000 THEN 'HIGH'
        WHEN merchant_category = 'high_risk_crypto_offramp' AND amount_sgd >= 2500 THEN 'MEDIUM'
        ELSE 'NORMAL'
    END AS risk_level,
    CASE
        WHEN tx_count_10m >= 5 AND total_sgd_10m >= 10000 THEN 'VELOCITY_BURST_AND_SMURFING'
        WHEN tx_count_10m >= 5 THEN 'HIGH_VELOCITY_BURST'
        WHEN total_sgd_10m >= 10000 THEN 'HIGH_VALUE_SMURFING'
        WHEN merchant_category = 'high_risk_crypto_offramp' AND amount_sgd >= 2500 THEN 'HIGH_RISK_CRYPTO_OFFRAMP'
        ELSE 'NONE'
    END AS alert_reason
FROM windowed_activity
WHERE
    tx_count_10m >= 5
    OR total_sgd_10m >= 10000
    OR (merchant_category = 'high_risk_crypto_offramp' AND amount_sgd >= 2500)
ORDER BY event_ts DESC