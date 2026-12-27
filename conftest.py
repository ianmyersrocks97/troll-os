"""Test runs must not add rows to this device's real flight recorder."""
import os

os.environ.setdefault("HIVE_FLIGHT_ROOT", "off")
