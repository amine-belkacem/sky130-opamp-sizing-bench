"""Skip simulator tests cleanly when ngspice is not installed."""

import pytest

from opamp_bench import ngspice


def pytest_collection_modifyitems(config, items):
    try:
        ngspice.find_ngspice()
        return
    except FileNotFoundError as exc:
        reason = str(exc)
    skip = pytest.mark.skip(reason=reason)
    for item in items:
        if "ngspice" in item.keywords:
            item.add_marker(skip)
