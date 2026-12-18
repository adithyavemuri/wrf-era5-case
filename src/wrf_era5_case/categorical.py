"""Select an explicit optional land-cover provider; default needs neither."""
from importlib import import_module


def provider(config):
    if config.land_cover not in {"corine", "osm"}:
        raise ValueError("Select geodata.land_cover='corine' or 'osm' first")
    return import_module(f".{config.land_cover}", __package__)
