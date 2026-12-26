"""ReGridIQ: advice on switching feeders back on after load shedding.

It tells a grid-station control-room engineer which 11 kV feeders to switch on first, and
how long to wait between them, so the shared grid-station transformer stays within its
limits. It only advises: it never controls equipment.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("regridiq")
except PackageNotFoundError:  # running from a source folder that is not installed
    __version__ = "0.0.0"
