"""Default JSON codec, independent of installed third-party packages."""

__all__ = ("JSONDecoder", "decode", "encode", "validate_decoded")

from .decoder import JSONDecoder, decode, validate_decoded
from .encoder import encode
