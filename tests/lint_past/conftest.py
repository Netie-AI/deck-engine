# Fixtures of past mistakes. Pytest must not collect them as tests.


def pytest_ignore_collect(collection_path, config):
    return True
