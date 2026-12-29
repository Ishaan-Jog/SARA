"""Create a private Compose configuration without replacing existing settings."""
from pathlib import Path
from secrets import token_hex

root = Path(__file__).resolve().parents[1]
template = (root / ".env.example").read_text(encoding="utf-8")
with (root / ".env.docker").open("x", encoding="utf-8") as out:
    for line in template.splitlines():
        if line.endswith("=GENERATE"):
            line = line.removesuffix("GENERATE") + token_hex(32)
        print(line, file=out)
print("Created .env.docker. Keep it private.")
