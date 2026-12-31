"""Build the iOS override and versioned rules from a desktop artifact."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
DESKTOP = ROOT / "dist" / "AkiraNyx-Clash-Party.js"
OUTPUT = ROOT / "dist" / "ios"
RULE_URL = "https://raw.githubusercontent.com/AkiraNyx/clash-party-override/main/dist/ios/rules"
REMOTE_PROVIDERS = ("anx-domains-cn", "anx-domains-foreign", "anx-ip-foreign")
RULE_FILENAMES = tuple(f"{name}.mrs" for name in REMOTE_PROVIDERS)
RETAIN_VERSIONS = 7
SCRIPT_LIMIT = 1 << 20
BUILD_DATA = re.compile(r"^const buildData = (.+);$", re.MULTILINE)
VERSION = re.compile("[0-9a-f]{64}")


def without_desktop_rules(source):
    # iOS Clash cannot assume the separate Tailscale VPN is active.
    # Older desktop artifacts predate the optional MagicDNS block.
    if "// BEGIN desktop MagicDNS" in source or "// END desktop MagicDNS" in source:
        source, count = re.subn(r"(?ms)^// BEGIN desktop MagicDNS\n.*?^// END desktop MagicDNS\n\n", "", source)
        if count != 1:
            raise ValueError("Expected one complete desktop MagicDNS block")
    for pattern in (
        r"(?ms)^const gameUdpGroup = .*?(?=^const directProviderName = )",
        r"(?m)^  \[gameUdpGroup\]: [^\n]+\n",
        r"(?m)^  managedGroupNames\.add\(gameUdpGroup\);\n",
        r'(?ms)^  const gameUdpNodes = .*?(?=^  groups\.set\("广告拦截")',
        r"(?ms)^  const gameProcessMatch = .*?(?=^  for \(const \[names, policy\] of services\))",
    ):
        source, count = re.subn(pattern, "", source)
        if count != 1:
            raise ValueError(f"Desktop game UDP code changed: {pattern}")
    return source


def rule_base_url(value):
    try:
        url = urlsplit(value)
        if (url.scheme == "https" and url.hostname and url.username is None
                and not any(char.isspace() or char in "?#" for char in value)):
            return value.rstrip("/")
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("Expected an HTTPS rules directory URL without credentials, query, or fragment")


def render(desktop, mihomo, base_url):
    declarations = BUILD_DATA.findall(desktop)
    if len(declarations) != 1:
        raise ValueError("Expected one desktop build-data declaration")
    data = json.loads(declarations[0])
    source = without_desktop_rules(desktop)
    rules = {}
    with TemporaryDirectory(prefix="clash-ios-") as directory:
        staging = Path(directory)
        for name, filename in zip(REMOTE_PROVIDERS, RULE_FILENAMES):
            definition = data["providers"][name]
            behavior, payload = definition["behavior"], definition["payload"]
            listing = staging / f"{name}.txt"
            listing.write_text("\n".join(payload) + "\n", encoding="utf-8", newline="\n")
            compiled = staging / filename
            subprocess.run([mihomo.resolve(), "convert-ruleset", behavior, "text", listing, compiled], check=True)
            rules[filename] = compiled.read_bytes()
            if not rules[filename]:
                raise ValueError(f"Mihomo produced an empty rule set: {filename}")

    digests = {filename: hashlib.sha256(content).hexdigest() for filename, content in rules.items()}
    version = hashlib.sha256(json.dumps(digests, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
    for name, filename in zip(REMOTE_PROVIDERS, RULE_FILENAMES):
        data["providers"][name] = {
            "type": "http", "behavior": data["providers"][name]["behavior"], "format": "mrs",
            "url": f"{base_url}/{version}/{filename}", "interval": 86400,
        }
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    script = BUILD_DATA.sub(lambda _: f"const buildData = {encoded};", source)
    script = "// iOS Clash 覆写。由 build-ios.py 从桌面构建产物生成。\n" + script.split("\n", 1)[1]
    script = script.encode("utf-8")
    if len(script) > SCRIPT_LIMIT:
        raise ValueError(f"iOS Clash override exceeds its URL import limit: {len(script)} bytes")
    return script, rules, version


def replace_file(path, content):
    with TemporaryDirectory(prefix=".write-", dir=path.parent) as directory:
        staged = Path(directory) / path.name
        staged.write_bytes(content)
        staged.replace(path)


def publish_local(output, script, rules, version):
    rules_dir = output / "rules"
    rules_dir.mkdir(parents=True, exist_ok=True)
    manifest = rules_dir / "versions.json"
    history = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else []
    if (not isinstance(history, list)
            or any(not isinstance(item, str) or VERSION.fullmatch(item) is None for item in history)
            or len(set(history)) != len(history)):
        raise ValueError(f"Invalid rules version history: {manifest}")

    current = rules_dir / version
    if current.exists():
        if any((current / filename).read_bytes() != content for filename, content in rules.items()):
            raise ValueError(f"Content does not match the existing rules version: {version}")
    else:
        with TemporaryDirectory(prefix=".rules-", dir=rules_dir) as directory:
            staged = Path(directory) / version
            staged.mkdir()
            for filename, content in rules.items():
                (staged / filename).write_bytes(content)
            staged.rename(current)

    # Keep the former flat URLs alive for scripts installed before version binding.
    for filename, content in rules.items():
        replace_file(rules_dir / filename, content)
    destination = output / "AkiraNyx-Clash-iOS.js"
    replace_file(destination, script)

    versions = [version, *(item for item in history if item != version)]
    retained, expired = versions[:RETAIN_VERSIONS], versions[RETAIN_VERSIONS:]
    for item in expired:
        old = rules_dir / item
        for filename in RULE_FILENAMES:
            (old / filename).unlink(missing_ok=True)
        if old.is_dir():
            old.rmdir()
    replace_file(manifest, (json.dumps(retained, indent=2) + "\n").encode("ascii"))
    print(f"{destination}: {len(script):,} bytes (rules {version})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mihomo", type=Path, help="Path to the Mihomo executable")
    parser.add_argument("--desktop", type=Path, default=DESKTOP, help="Desktop override to read")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="iOS output directory")
    parser.add_argument("--rule-base-url", type=rule_base_url, default=RULE_URL,
                        help="Published HTTPS rules directory, before the generated version path")
    args = parser.parse_args()

    rendered = render(args.desktop.read_text(encoding="utf-8"), args.mihomo, args.rule_base_url)
    publish_local(args.output, *rendered)


if __name__ == "__main__":
    main()
