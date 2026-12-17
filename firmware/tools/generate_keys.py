#!/usr/bin/env python3
"""Creates include/secrets.h with a random AppKey. Never overwrites an existing file."""
import pathlib, secrets, sys
target = pathlib.Path(__file__).resolve().parent.parent / "include" / "secrets.h"
template = target.with_name("secrets.example.h").read_text()
key = secrets.token_bytes(16)
text = template.replace("{0}", "{" + ", ".join(f"0x{b:02X}" for b in key) + "}")
text = text.replace("// Copy to include/secrets.h or create it with tools/generate_keys.py.\n", "")
try:
    with open(target, "x") as f:
        f.write(text)
except FileExistsError:
    sys.exit(f"{target} already exists. Back it up and remove it to create a new one.")
target.chmod(0o600)
print(f"Written: {target}\nEnter the AppKey from this file on the LoRaWAN server.")
