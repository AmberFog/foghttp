"""Default JSON codec, independent of installed third-party packages."""

__all__ = ("JSONDecoder", "decode", "encode")

from .decoder import JSONDecoder, decode
from .encoder import encode
