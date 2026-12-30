"""JellyPlayer: Jellyfin desktop client playing everything in Direct Play via libmpv."""

VERSION = "0.5"  # raised by hand; scripts/release.py adds the build number, for the TV app too

try:
    from jellyplayer._build import BUILD  # written by scripts/build.ps1
except ImportError:  # from the sources
    BUILD = 0

__version__ = f"{VERSION}.{BUILD}"
