"""Build the iOS override from the current desktop artifact."""

import argparse
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "dist" / "ios"
RULE_URL = "https://raw.githubusercontent.com/AkiraNyx/clash-party-override/main/dist/ios/rules"
REMOTE_PROVIDERS = ("anx-domains-cn", "anx-domains-foreign", "anx-ip-foreign")
SCRIPT_LIMIT = 1 << 20
BUILD_DATA = re.compile(r"^const buildData = (.+);$", re.MULTILINE)


def without_windows_game_rules(source):
    for pattern in (
        r"(?ms)^const gameUdpGroup = .*?(?=^const directProviderName = )",
        r"(?m)^  \[gameUdpGroup\]: [^\n]+\n",
        r"(?m)^  managedGroupNames\.add\(gameUdpGroup\);\n",
        r"(?ms)^  const gameUdpNodes = .*?(?=^  groups\.set\(\"广告拦截\")",
        r"(?ms)^  const gameProcessMatch = .*?(?=^  for \(const \[names, policy\] of services\))",
    ):
        source, count = re.subn(pattern, "", source)
        if count != 1:
            raise ValueError(f"Desktop game UDP code changed: {pattern}")
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mihomo", type=Path, help="Path to the Mihomo executable")
    args = parser.parse_args()

    desktop = (ROOT / "dist" / "AkiraNyx-Clash-Party.js").read_text(encoding="utf-8")
    declarations = BUILD_DATA.findall(desktop)
    if len(declarations) != 1:
        raise ValueError("Expected one desktop build-data declaration")
    data = json.loads(declarations[0])
    source = without_windows_game_rules(desktop)
    with TemporaryDirectory(prefix="clash-ios-") as directory:
        staging = Path(directory)
        for name in REMOTE_PROVIDERS:
            definition = data["providers"][name]
            behavior, payload = definition["behavior"], definition["payload"]
            listing = staging / f"{name}.txt"
            listing.write_text("\n".join(payload) + "\n", encoding="utf-8", newline="\n")
            compiled = staging / f"{name}.mrs"
            subprocess.run([args.mihomo.resolve(), "convert-ruleset", behavior, "text", listing, compiled], check=True)
            data["providers"][name] = {
                "type": "http", "behavior": behavior, "format": "mrs",
                "url": f"{RULE_URL}/{compiled.name}", "interval": 86400,
            }

        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        script = BUILD_DATA.sub(lambda _: f"const buildData = {encoded};", source)
        script = "// iOS Clash 覆写。由 build-ios.py 从桌面构建产物生成。\n" + script.split("\n", 1)[1]
        size = len(script.encode("utf-8"))
        if size > SCRIPT_LIMIT:
            raise ValueError(f"iOS Clash override exceeds its URL import limit: {size} bytes")

        rules_dir = OUTPUT / "rules"
        rules_dir.mkdir(parents=True, exist_ok=True)
        for name in REMOTE_PROVIDERS:
            filename = f"{name}.mrs"
            (rules_dir / filename).write_bytes((staging / filename).read_bytes())
        destination = OUTPUT / "AkiraNyx-Clash-iOS.js"
        destination.write_text(script, encoding="utf-8", newline="\n")
        print(f"{destination.relative_to(ROOT)}: {size:,} bytes")


if __name__ == "__main__":
    main()
