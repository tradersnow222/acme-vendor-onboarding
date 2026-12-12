"""The unit tests check the shipped demo data, so they pin the shipped demo config.

A fork's own config is saved as FORK_CONFIG and exercised by tests/test_fork_config.py,
so VENDOR_MANAGEMENT_CONFIG=<your file> make test still runs your config end to end.
"""
import os

_fork = (os.environ.pop("VENDOR_MANAGEMENT_CONFIG", "").strip()
         or os.environ.pop("VENDOR_ONBOARDING_CONFIG", "").strip())
os.environ.pop("VENDOR_ONBOARDING_CONFIG", None)
if _fork:
    os.environ["FORK_CONFIG"] = _fork
