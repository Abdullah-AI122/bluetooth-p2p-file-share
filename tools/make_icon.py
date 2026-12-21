"""
Draw the app icon and save it as assets/icon.ico (+ a PNG preview).

The icon: a blue rounded square with two white arrows going in opposite
directions, meaning "files going back and forth between two peers".

Run once after changing the design:   python tools/make_icon.py
(Needs Pillow:  pip install pillow. Only needed to *make* the icon,
 the app itself does not use Pillow.)
"""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 1024                      # draw big, then shrink = smooth edges
TOP_COLOR = (92, 156, 255)       # light blue
BOTTOM_COLOR = (36, 84, 214)     # deep blue
WHITE = (255, 255, 255, 255)

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def gradient_background() -> Image.Image:
    """A vertical blue gradient cut into a rounded square."""
    gradient = Image.new("RGBA", (SIZE, SIZE))
    pixels = gradient.load()
    for y in range(SIZE):
        t = y / (SIZE - 1)
        color = tuple(round(a + (b - a) * t) for a, b in zip(TOP_COLOR, BOTTOM_COLOR)) + (255,)
        for x in range(SIZE):
            pixels[x, y] = color

    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle((40, 40, SIZE - 40, SIZE - 40), radius=230, fill=255)
    icon = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    icon.paste(gradient, mask=mask)
    return icon


def draw_arrow(draw: ImageDraw.ImageDraw, y: int, start_x: int, end_x: int) -> None:
    """A thick arrow from start_x to end_x at height y, pointing towards end_x."""
    direction = 1 if end_x > start_x else -1
    head_length, head_half_height, thickness = 170, 125, 84

    shaft_end = end_x - direction * (head_length - 10)
    draw.line((start_x, y, shaft_end, y), fill=WHITE, width=thickness)
    radius = thickness // 2
    draw.ellipse((start_x - radius, y - radius, start_x + radius, y + radius), fill=WHITE)  # round tail
    draw.polygon(
        [(end_x - direction * head_length, y - head_half_height),
         (end_x, y),
         (end_x - direction * head_length, y + head_half_height)],
        fill=WHITE,
    )


def main() -> None:
    icon = gradient_background()
    draw = ImageDraw.Draw(icon)
    draw_arrow(draw, y=392, start_x=250, end_x=790)   # top arrow  -> right
    draw_arrow(draw, y=632, start_x=774, end_x=234)   # bottom arrow <- left

    ASSETS.mkdir(exist_ok=True)
    icon.resize((256, 256), Image.LANCZOS).save(ASSETS / "icon.png")
    icon.save(ASSETS / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"Saved {ASSETS / 'icon.ico'}")


if __name__ == "__main__":
    main()
