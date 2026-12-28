"""Compatibility entry point for the shared seed reconciliation CLI."""

from _common import reconcile_datasets


def main():
    return reconcile_datasets("order_items")


if __name__ == "__main__":
    raise SystemExit(main())
