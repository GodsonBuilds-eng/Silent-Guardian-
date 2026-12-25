"""Demo geography: Amara's commute in Oyigbo, Rivers State, Nigeria.

Coordinates are approximate and for demonstration only. To simulate another
city, add a ``World`` here (see FEATURES.md -> "Add a simulated world").
"""

from __future__ import annotations

from dataclasses import dataclass, field

from silent_guardian.geo import LatLon


@dataclass
class Waypoint:
    lat: float
    lon: float
    label: str

    @property
    def point(self) -> LatLon:
        return self.lat, self.lon


@dataclass
class World:
    name: str
    origin: Waypoint
    home: Waypoint
    route: list[Waypoint]                     # origin ... home, along the usual road
    habitual_stop: Waypoint                   # a place visited on some days (market)
    habitual_stop_at_m: float                 # distance along the route where it is
    danger_path: list[Waypoint]               # where an abductor takes the user
    diverge_at_m: float                       # distance along the route where it starts
    road_label: str = "the road"
    notes: list[str] = field(default_factory=list)


OYIGBO = World(
    name="Oyigbo, Rivers State (Nigeria)",
    origin=Waypoint(4.9010, 7.2050, "Farm"),
    home=Waypoint(4.8780, 7.1360, "Home"),
    route=[
        Waypoint(4.9010, 7.2050, "Farm"),
        Waypoint(4.8975, 7.1900, "Oyigbo Road"),
        Waypoint(4.8920, 7.1750, "Oyigbo Road"),
        Waypoint(4.8850, 7.1600, "Oyigbo Road"),
        Waypoint(4.8810, 7.1480, "Oyigbo Road"),
        Waypoint(4.8780, 7.1360, "Home"),
    ],
    habitual_stop=Waypoint(4.8850, 7.1600, "Oyigbo Market"),
    habitual_stop_at_m=5150.0,
    danger_path=[
        Waypoint(4.8700, 7.1700, "Unknown road"),
        Waypoint(4.8450, 7.1100, "Unknown area"),
        Waypoint(4.8233, 7.0570, "Eleme Junction"),
    ],
    diverge_at_m=3300.0,
    road_label="Oyigbo Road",
)

WORLDS = {"oyigbo": OYIGBO}
