WITH payments AS (
    SELECT * FROM {{ ref('silver_clean_payments') }}
),
alerts AS (
    SELECT event_id, risk_level FROM {{ ref('gold_fraud_alerts') }}
)

SELECT
    p.partition_date,
    p.currency AS source_currency,
    COUNT(p.event_id) AS total_transfers,
    COUNT(DISTINCT p.from_account) AS unique_senders,
    ROUND(SUM(p.original_amount), 2) AS total_original_volume,
    ROUND(SUM(p.amount_sgd), 2) AS total_volume_sgd,
    COUNT(a.event_id) AS flagged_fraud_count,
    ROUND(
        100.0 * COUNT(a.event_id) / NULLIF(COUNT(p.event_id), 0),
        2
    ) AS fraud_rate_pct
FROM payments p
LEFT JOIN alerts a ON p.event_id = a.event_id
GROUP BY 1, 2
ORDER BY 1 DESC, 6 DESC