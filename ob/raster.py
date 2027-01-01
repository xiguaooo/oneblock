"""Compile images once. No SVG parser, file fetch or graphics library in a player."""

from functools import lru_cache
from io import BytesIO
from pathlib import Path
import re


@lru_cache(maxsize=128)
def decode(path, stamp):
    from PIL import Image

    blob = Path(path).read_bytes()
    if path.suffix.lower() == ".svg":
        import resvg_py

        # No external resource directory; discard external references.
        svg = blob.decode("utf-8-sig", errors="replace")
        svg = re.sub(
            r"""(?:xlink:)?href\s*=\s*(["'])(?!#|data:).*?\1""",
            "",
            svg,
            flags=re.I | re.S,
        )
        try:
            blob = resvg_py.svg_to_bytes(svg_string=svg, skip_system_fonts=True)
        except ValueError as ex:
            if "invalid size" not in str(ex):
                raise
            # Scratch exports empty costumes with a zero-sized viewport.
            return 1, 1, bytes(4)
    with Image.open(BytesIO(blob)) as image:
        if image.width * image.height > 16777216:
            raise ValueError("costume exceeds 16M pixels")
        return image.width, image.height, image.convert("RGBA").tobytes()
