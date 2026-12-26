"""Create .env from .env.example with random local secrets. Never overwrites an existing .env."""

import secrets
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
target = root / ".env"
if target.exists():
    sys.exit(".env already exists; leaving it unchanged.")
fill = {
    "SECRET_KEY": secrets.token_urlsafe(48),
    "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
    "DEMO_PASSWORD": "Demo-" + secrets.token_urlsafe(9) + "7a",
}
lines = []
for line in (root / ".env.example").read_text(encoding="utf-8").splitlines():
    key = line.split("=", 1)[0]
    lines.append(f"{key}={fill[key]}" if key in fill else line)
target.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("Created .env. The demo account password is in it, under DEMO_PASSWORD.")
