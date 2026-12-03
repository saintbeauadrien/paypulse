from decimal import Decimal


def build_double_entry_legs(transfer_id: str, from_account: str, to_account: str, amount: Decimal) -> list[dict]:
    if amount <= Decimal("0.00"):
        raise ValueError("Transfer amount must be strictly positive")
    if from_account == to_account:
        raise ValueError("Self-transfers are not permitted")

    return [
        {
            "transfer_id": transfer_id,
            "account_id": from_account,
            "direction": "DEBIT",
            "signed_amount": -amount,
        },
        {
            "transfer_id": transfer_id,
            "account_id": to_account,
            "direction": "CREDIT",
            "signed_amount": amount,
        },
    ]


def test_double_entry_zero_sum_invariant():
    legs = build_double_entry_legs(
        transfer_id="tr_inv_001",
        from_account="acc_sg_alice",
        to_account="acc_id_budi",
        amount=Decimal("1250.75"),
    )
    net_balance = sum(leg["signed_amount"] for leg in legs)
    assert len(legs) == 2
    assert net_balance == Decimal("0.00")


def test_rejects_invalid_or_self_transfers():
    try:
        build_double_entry_legs("tr_bad_1", "acc_a", "acc_b", Decimal("-10.00"))
        assert False, "Expected ValueError for negative amount"
    except ValueError:
        pass

    try:
        build_double_entry_legs("tr_bad_2", "acc_a", "acc_a", Decimal("50.00"))
        assert False, "Expected ValueError for self-transfer"
    except ValueError:
        pass