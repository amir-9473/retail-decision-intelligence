from importlib.metadata import version

import retail_intelligence


def test_installed_package_can_be_imported() -> None:
    assert retail_intelligence.__name__ == "retail_intelligence"
    assert version("retail-decision-intelligence")
