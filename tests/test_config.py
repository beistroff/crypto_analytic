from marketpigeon.config import load

from sentinel.config import backup_bucket


def test_defaults_match_terraform():
    """terraform/env creates these names; the pinned CLI and the experiment must use them."""
    settings = load({})
    assert settings.region == "us-east-1"
    assert (settings.real_table, settings.sim_table) == ("sentinel-real", "sentinel-sim")
    assert backup_bucket() == "openclaw-files"
