import os
import sys
from pathlib import Path
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_CANDIDATES = [
    REPO_ROOT / "resources" / "icon_modern_k.jpg",
    Path("/Users/halil/.gemini/antigravity/brain/b2445b6c-a0a6-4610-a33e-fa91c7c5b750/icon_modern_k_1791666697263.jpg"),
]

OUTPUT_DIR = REPO_ROOT / "middleware" / "icons"

TARGETS = {
    "apple-touch-icon.png": (180, 180),
    "icon-192.png": (192, 192),
    "icon-512.png": (512, 512),
}

def find_source_image():
    for p in SOURCE_CANDIDATES:
        if p.exists():
            return p
    raise FileNotFoundError(f"Source icon image not found in: {SOURCE_CANDIDATES}")

def main():
    src_path = find_source_image()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    # Save a backup in resources for reproducibility
    backup_path = REPO_ROOT / "resources" / "icon_modern_k.jpg"
    if not backup_path.exists() and src_path != backup_path:
        import shutil
        shutil.copyfile(src_path, backup_path)
    
    with Image.open(src_path) as im:
        rgb_im = im.convert("RGB")
        for filename, size in TARGETS.items():
            dest = OUTPUT_DIR / filename
            resized = rgb_im.resize(size, Image.Resampling.LANCZOS)
            resized.save(dest, format="PNG", optimize=True)
            print(f"Generated {dest} ({size[0]}x{size[1]})")

if __name__ == "__main__":
    main()
