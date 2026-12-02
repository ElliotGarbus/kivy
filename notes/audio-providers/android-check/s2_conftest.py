"""conftest.py for running test_audio_behavior.py inside the check app
(run_s2.sh copies it to src/s2/conftest.py). Kivy's own kivy_clock fixture
pushes a new Clock; inside a running app the tests use the app's Clock."""

import pytest


@pytest.fixture
def kivy_clock():
    from kivy.clock import Clock
    yield Clock
