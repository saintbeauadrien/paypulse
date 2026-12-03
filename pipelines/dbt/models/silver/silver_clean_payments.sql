WITH
    raw_bronze AS (
        SELECT
            *
        FROM
            read_parquet (
                's3://paypulse-dev-lakehouse-local/bronze/*/*.parquet',
                hive_partitioning = true
            )
    ),
    deduplicated AS (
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
            CAST(ingested_at AS TIMESTAMPTZ) AS ingested_ts,
            dt AS partition_date,
            ROW_NUMBER() OVER (
                PARTITION BY
                    event_id
                ORDER BY
                    CAST(ingested_at AS TIMESTAMPTZ) ASC
            ) AS row_num
        FROM
            raw_bronze
    )
SELECT
    event_id,
    transfer_id,
    from_account,
    to_account,
    original_amount,
    currency,
    amount_sgd,
    merchant_category,
    event_ts,
    ingested_ts,
    partition_date
FROM
    deduplicated
WHERE
    row_num = 1