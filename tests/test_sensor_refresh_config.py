"""Test sensor refresh configuration constants."""

import pytest


def test_poll_intervals_constant():
    """Test that POLL_INTERVALS dict exists with correct values."""
    from modules.sensors.service import POLL_INTERVALS

    assert isinstance(POLL_INTERVALS, dict)
    assert POLL_INTERVALS["vehicle_status"] == 30
    assert POLL_INTERVALS["station_status"] == 60
    assert POLL_INTERVALS["charging"] == 60


def test_backward_compat_auto_refresh():
    """Test backward compatibility constant still exists."""
    from modules.sensors.service import _AUTO_REFRESH_INTERVAL_SECONDS

    assert _AUTO_REFRESH_INTERVAL_SECONDS == 30


if __name__ == "__main__":
    pytest.main([__file__, "-v"])