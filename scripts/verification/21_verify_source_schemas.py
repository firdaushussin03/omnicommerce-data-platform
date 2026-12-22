"""Verify both development source schemas. Exit 0 matches, 1 drift, 2 error."""

import sys

from _common import development_engine
from validation.schema_catalogs import inspect_source
from validation.schema_contracts import SECTIONS, SCOPE, compare_schema, load_contract


def main():
    try:
        contract = load_contract()
    except Exception as error:
        print(f"ERROR contract loading ({type(error).__name__})", file=sys.stderr)
        return 2

    print(f"Source schema verification v{contract['version']}")
    code = 0
    for source in SCOPE:
        try:
            with development_engine(source) as engine:
                actual = inspect_source(engine, source)
            issues = compare_schema(contract[source], actual)
            counts = [sum(len(t[s]) for t in actual.values()) for s in SECTIONS]
            print(f"{source} | {len(actual)} tables | {counts[0]} columns | "
                  f"{counts[1]} constraints | {counts[2]} indexes")
            if issues:
                code = max(code, 1)
                print(f"FAIL {source} | differences={len(issues)}")
                for issue in issues[:20]:
                    print(f"  - {issue}")
                if len(issues) > 20:
                    print(f"  ... {len(issues) - 20} additional differences")
            else:
                print(f"PASS {source}")
        except Exception as error:
            # Driver errors can include sensitive connection details.
            print(f"ERROR {source} ({type(error).__name__})", file=sys.stderr)
            code = 2

    print("Overall", ("PASS", "FAIL", "ERROR")[code])
    return code


if __name__ == "__main__":
    raise SystemExit(main())
