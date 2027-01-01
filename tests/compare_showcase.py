from pathlib import Path
from PIL import Image, ImageChops, ImageDraw
import subprocess, os, json, sys

TARGETS = ["python", "cpp", "js", "rust", "java"]
out = Path("showcase/evidence")
heads = []
images = []
for lang in TARGETS:
    d = Path("showcase") / lang
    cmd = {
        "python": ["python3", "main.py", "--headless"],
        "cpp": ["./headless"],
        "java": ["java", "Main", "--headless"],
        "rust": ["target/debug/oneblock-player", "--headless"],
        "js": ["node", "main.js", "--headless"],
    }[lang]
    r = subprocess.run(
        [*cmd, "--frames", "240"], cwd=d, capture_output=True, timeout=30, check=True
    )
    heads.append(r.stdout)
    print(lang, repr(r.stdout), r.stderr[:100])
    assert r.stdout == heads[0] and r.stdout.endswith(b"FINAL 2\n")
    img = Image.open(out / (lang + ".png")).convert("RGB")
    print(lang, img.size, img.getpixel((0, 0)))
    images.append(img)
(out / "headless.log").write_text(
    "EmberBay.sb3 | neutral input | 240 frames | stdout byte comparison\n"
    + "\n".join(f"[{lang}]\n{head.decode()}" for lang, head in zip(TARGETS, heads))
    + "IDENTICAL\n"
)
canvas = Image.new("RGB", (1488, 820), "#0c1025")
draw = ImageDraw.Draw(canvas)
for idx, (name, img) in enumerate(zip(TARGETS, images)):
    x = 12 + 492 * (idx % 3)
    y = 12 + 404 * (idx // 3)
    draw.text((x, y), name.upper() + "   /   FRAME 060", fill="#86f6dc", font_size=16)
    canvas.paste(img, (x, y + 24))
    if img.size == images[0].size:
        d = ImageChops.difference(img, images[0])
        print(
            name,
            "diff px",
            sum(p != (0, 0, 0) for p in d.get_flattened_data()),
            d.getbbox(),
        )
draw.text((1028, 555), "EMBER BAY", fill="#ffca60", font_size=44)
draw.text(
    (1030, 620),
    "ONEBLOCK     /     30 Hz     /     02.00 s",
    fill="#86f6dc",
    font_size=18,
)
canvas.save(out / "comparison.png")
