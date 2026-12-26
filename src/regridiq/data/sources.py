"""Where the public data comes from. docs/DATA.md has the licences and what to check."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

_PRECON = "https://opendata.com.pk/dataset/87ff73c8-4dd8-4247-9031-b3f1a4ee5cbc/resource"
_REWDP = "https://web.lums.edu.pk/~eig/gallery/datasets/rewdp"
_OPEN_METEO = (
    "https://archive-api.open-meteo.com/v1/archive?latitude=31.52&longitude=74.36"
    "&start_date=2018-01-01&end_date=2019-12-31&hourly=temperature_2m"
    "&timezone=Asia%2FKarachi&format=csv"
)

CC0 = "CC0-1.0"
REWDP_LICENCE = "No licence named: ask LUMS before publishing results from it"


@dataclass(frozen=True)
class Source:
    """One file to download."""

    key: str  # short name for the command line
    group: str  # also the folder under data/raw
    title: str
    url: str
    filename: str
    licence: str
    size_bytes: int | None = None  # checked after download when known
    sha256: str | None = None  # checked after download when known
    unpack: bool = False  # an archive to unpack next to the download


PRECON: tuple[Source, ...] = (
    Source(
        "precon-1-10",
        "precon",
        "PRECON houses 1-10",
        f"{_PRECON}/19f7fa4d-bcfd-428b-8644-e181cd2927bf/download/precon-house-1-10.rar",
        "precon-house-1-10.rar",
        CC0,
        45_756_390,
        unpack=True,
    ),
    Source(
        "precon-11-20",
        "precon",
        "PRECON houses 11-20",
        f"{_PRECON}/8a1d7e4d-f585-4741-8e9a-488e58d95dab/download/precon-house-11-20.rar",
        "precon-house-11-20.rar",
        CC0,
        45_088_693,
        unpack=True,
    ),
    Source(
        "precon-21-31",
        "precon",
        "PRECON houses 21-31",
        f"{_PRECON}/d778a997-6aa5-4f9b-af2f-1fa4d2ea4b14/download/precon-house-21-31.rar",
        "precon-house-21-31.rar",
        CC0,
        38_879_531,
        unpack=True,
    ),
    Source(
        "precon-31-42",  # holds 31-34 and 36-42: no house 35, and House31.csv repeats 21-31's
        "precon",
        "PRECON houses 31-42",
        f"{_PRECON}/54367ef0-2113-479a-b446-b82053963863/download/precon-house-31-42.rar",
        "precon-house-31-42.rar",
        CC0,
        45_268_211,
        unpack=True,
    ),
    Source(
        "precon-metadata",
        "precon",
        "PRECON house details (size, people, air conditioners, UPS units)",
        f"{_PRECON}/5bf71f89-6e38-4325-b021-d9121400c355/download/metadata.csv",
        "metadata.csv",
        CC0,
        4_048,
    ),
)

WEATHER = Source(
    "open-meteo-lahore",
    "weather",
    "Lahore hourly air temperature, 2018-2019 (Open-Meteo)",
    _OPEN_METEO,
    "lahore_temperature_2018_2019.csv",
    "CC BY 4.0, credit Open-Meteo; check the free-use terms",
)

# REWD-P: the dataset page lists these files; the house numbers run on from city to city.
REWDP_CITIES: dict[str, range] = {
    "Lahore": range(1, 11),
    "Multan": range(11, 21),
    "Peshawar": range(21, 31),
    "Karachi": range(31, 41),
    "Islamabad": range(41, 51),
    "Skardu": range(51, 60),
}


def _rewdp() -> tuple[Source, ...]:
    houses = [
        Source(
            f"rewdp-house-{number}",
            "rewdp",
            f"REWD-P house {number} ({city})",
            f"{_REWDP}/{city}/{city.lower()}_House{number}.csv",
            f"{city.lower()}_House{number}.csv",
            REWDP_LICENCE,
        )
        for city, numbers in REWDP_CITIES.items()
        for number in numbers
    ]
    weather = [
        Source(
            f"rewdp-weather-{city.lower()}",
            "rewdp",
            f"REWD-P weather ({city})",
            f"{_REWDP}/weather_dataset/{city}.csv",
            f"weather_{city.lower()}.csv",
            REWDP_LICENCE,
        )
        for city in REWDP_CITIES
    ]
    return (*houses, *weather)


OUTAGE_SCRIPTS = Source(
    "outage-scripts",
    "outage_scripts",
    "PRECON load-flexibility analysis files (Mendeley Data 38cvx3fzg7)",
    "https://data.mendeley.com/public-files/datasets/38cvx3fzg7/files/"
    "d1a902fa-9794-4f40-a40e-778036c08e88/file_downloaded",
    "precon-analysis.zip",
    "LGPL: read it for ideas, do not copy it into this MIT repo",
    230_526_880,
    "b707473d05de89fc4aa96d4356017a1c77047abb743558335283ed1606c629b9",
    unpack=True,
)

ALL_SOURCES: tuple[Source, ...] = (*PRECON, WEATHER, *_rewdp(), OUTAGE_SCRIPTS)
GROUPS: tuple[str, ...] = ("precon", "weather", "rewdp", "outage_scripts")
DEFAULT_GROUPS: tuple[str, ...] = ("precon", "weather")


def select(groups: Iterable[str] | None = None) -> list[Source]:
    """The sources in the named groups (default: the PRECON homes and Lahore weather)."""
    wanted = tuple(groups) if groups else DEFAULT_GROUPS
    unknown = sorted(set(wanted) - set(GROUPS))
    if unknown:
        raise ValueError(f"Unknown data group {unknown}; choose from {list(GROUPS)}")
    return [source for source in ALL_SOURCES if source.group in wanted]
