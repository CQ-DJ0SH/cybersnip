#!/usr/bin/env python3
"""Creates include/secrets.h with a random AppKey and update key. Never overwrites existing keys;
an existing file without update key gets one added."""
import pathlib, re, secrets, sys
target = pathlib.Path(__file__).resolve().parent.parent / "include" / "secrets.h"
template = target.with_name("secrets.example.h").read_text()


def array(n):
    return "{" + ", ".join(f"0x{b:02X}" for b in secrets.token_bytes(n)) + "}"


if target.exists():
    text = target.read_text()
    if "UPDATE_KEY" in text:
        sys.exit(f"{target} already exists. Back it up and remove it to create a new one.")
    block = re.search(r"\n// Key that authenticates.*?UPDATE_KEY\[32\] = \{0\};\n", template, re.S).group(0)
    target.write_text(text.rstrip("\n") + "\n" + block.replace("{0}", array(32)))
    print(f"Update key added to {target}. The AppKey is unchanged.")
    sys.exit()

text = template.replace("APP_KEY[16] = {0}", "APP_KEY[16] = " + array(16))
text = text.replace("UPDATE_KEY[32] = {0}", "UPDATE_KEY[32] = " + array(32))
text = text.replace("// Copy to include/secrets.h or create it with tools/generate_keys.py.\n", "")
with open(target, "x") as f:
    f.write(text)
target.chmod(0o600)
print(f"Written: {target}\nEnter the AppKey from this file on the LoRaWAN server.")
