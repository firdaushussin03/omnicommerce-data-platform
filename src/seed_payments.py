"""Run the optional payment stage after orders and baskets have committed."""

from time import perf_counter

from extract_payment_references import extract_payment_references
from generate_payments import generate_payments
from load_payments import load_payments


def seed_payments(
    engine,
    *,
    expected_order_ids: set[str],
    batch_size: int,
    seed: int,
    target: str,
) -> dict:
    """Use the verified e-commerce engine and the requested order population."""
    start = perf_counter()
    references = extract_payment_references(engine)
    if {ref["order_id"] for ref in references} != expected_order_ids:
        raise ValueError("Payment references differ from the requested order IDs.")
    extracted = perf_counter()

    payments = generate_payments(references, seed=seed)
    generated = perf_counter()

    # The loader validates the attempts, rechecks the baskets under lock,
    # inserts missing rows and verifies the stored rows before committing.
    result = load_payments(
        engine=engine,
        payments=payments,
        references=references,
        batch_size=batch_size,
        target=target,
    )
    loaded = perf_counter()

    return {
        **result,
        "orders": len(references),
        "generated": len(payments),
        "extraction_seconds": extracted - start,
        "generation_seconds": generated - extracted,
        "loading_seconds": loaded - generated,
    }
