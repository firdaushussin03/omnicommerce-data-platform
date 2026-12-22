"""Compare source metadata with a reviewed, version-controlled contract."""

from pathlib import Path

import yaml


CONTRACT = Path(__file__).parent / "contracts" / "source_schemas_v1.yaml"
SCOPE = {
    "crm": {"customers", "customer_addresses"},
    "ecommerce": {"products", "orders", "order_items", "payments"},
}
SECTIONS = ("columns", "constraints", "indexes")


class UniqueKeyLoader(yaml.SafeLoader):
    """Reject duplicate YAML keys instead of silently dropping earlier rules."""

    def construct_mapping(self, node, deep=False):
        values = super().construct_mapping(node, deep=deep)
        if len(values) != len(node.value):
            raise ValueError("Duplicate schema contract key.")
        return values


def load_contract(path=CONTRACT):
    with path.open(encoding="utf-8") as stream:
        data = yaml.load(stream, Loader=UniqueKeyLoader)
    if not isinstance(data, dict) or set(data) != {"version", *SCOPE}:
        raise ValueError("Invalid source contract structure.")
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("Expected schema contract version 1.")
    for source, names in SCOPE.items():
        if not isinstance(data[source], dict) or set(data[source]) != names:
            raise ValueError(f"Invalid table list for {source}.")
        for name, spec in data[source].items():
            if not isinstance(spec, dict) or set(spec) != {"kind", *SECTIONS}:
                raise ValueError(f"Invalid table specification for {name}.")
            if not isinstance(spec["kind"], str) or not spec["kind"].strip():
                raise ValueError(f"Invalid table kind for {name}.")
            for section in SECTIONS:
                rules = spec[section]
                if not isinstance(rules, dict) or not rules or not all(
                    isinstance(item, str) and item.strip()
                    for pair in rules.items() for item in pair
                ):
                    raise ValueError(f"Invalid rules for {name}.{section}.")
    return data


def compare_schema(expected, actual):
    """Check all named tables strictly. Other tables are outside the contract."""
    issues = []
    for table, rules in expected.items():
        if table not in actual:
            issues.append(f"{table} missing or inaccessible")
            continue
        observed = actual[table]
        if rules["kind"] != observed["kind"]:
            issues.append(f"{table} expected {rules['kind']}, found {observed['kind']}")
        for section in SECTIONS:
            wanted, found = rules[section], observed[section]
            for name in sorted(wanted.keys() | found.keys()):
                key = f"{table}.{section}.{name}"
                if name not in found:
                    issues.append(f"{key} missing")
                elif name not in wanted:
                    issues.append(f"{key} unexpected")
                elif wanted[name] != found[name]:
                    issues.append(f"{key} expected {wanted[name]}, found {found[name]}")
    return issues
