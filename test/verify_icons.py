import sys
from pathlib import Path
from PIL import Image

def test_icons():
    icons_dir = Path(__file__).resolve().parent.parent / "middleware" / "icons"
    expected = {
        "apple-touch-icon.png": (180, 180),
        "icon-192.png": (192, 192),
        "icon-512.png": (512, 512),
    }
    for name, expected_size in expected.items():
        path = icons_dir / name
        assert path.exists(), f"Missing icon: {name}"
        with Image.open(path) as im:
            assert im.format == "PNG", f"{name} is not a PNG"
            assert im.size == expected_size, f"{name} size is {im.size}, expected {expected_size}"
    print("All icons verified successfully!")

if __name__ == "__main__":
    test_icons()
