"""Build the self-contained Clash Party override from MetaCubeX data."""

import argparse
import base64
import hashlib
import json
import os
import re
from http.client import HTTPException
from ipaddress import IPv4Address, IPv4Network, ip_network, summarize_address_range
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "dist" / "AkiraNyx-Clash-Party.js"
GEO_HEAD = "https://api.github.com/repos/MetaCubeX/meta-rules-dat/git/ref/heads/release"
GEO_URLS = (
    "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/{commit}/",
    "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@{commit}/",
)
TELEGRAM_CIDRS = "https://core.telegram.org/resources/cidr.txt"
GEO_SIZE_LIMIT = 32 * 1024 * 1024
TELEGRAM_SIZE_LIMIT = 64 * 1024
DEFAULT_BOOTSTRAP = "https://223.5.5.5/dns-query"

# Ordered from dedicated services to broad categories. DNS follows the same domain order.
# Each entry is (provider name, policy, DNS class, GeoSite labels, extra domains).
# In extra domains, "+." means domain and subdomains. Other entries are exact.
SERVICES = [
    ("ads", "广告拦截", None, "category-ads-all", ()),
    ("openai", "OpenAI", "foreign", "openai", ()),
    # Supplement https://ip.net.coffee/claude/site.html with exact hosts.
    ("anthropic", "Anthropic", "foreign", "anthropic", (
        "anthropic.com.cdn.cloudflare.net", "anthropic.auth0.com",
        "anthropic-com.ghost.io", "browser-intake-us5-datadoghq.com",
    )),
    ("deepseek", "DeepSeek", "cn", "deepseek", ()),
    ("copilot", "微软 Copilot", "foreign", "", (
        "+.copilot.com", "+.copilot.microsoft.com", "+.copilot.cloud.microsoft",
        "+.copilot-stg.com",
    )),
    ("github-copilot", "GitHub Copilot", "foreign", "github-copilot", ()),
    ("gemini", "Gemini", "foreign", "google-gemini", ()),
    ("apple-ai", "Apple Intelligence", "foreign", "apple-intelligence", (
        "cp4.cloudflare.com",
    )),
    ("other-ai-cn", "其他国内 AI", "cn", "category-ai-cn", ()),
    ("other-ai-foreign", "其他国外 AI", "foreign", "category-ai-!cn", ()),
    ("telegram", "Telegram", "foreign", "telegram", ()),
    ("youtube", "Youtube", "foreign", "youtube", ()),
    ("netflix", "Netflix", "foreign", "netflix", ()),
    ("bili-intl", "其他国外流媒体", "foreign", "biliintl", ()),
    ("iqiyi-intl", "其他国外流媒体", "foreign", "", ("+.iq.com",)),
    ("media-foreign", "其他国外流媒体", "foreign",
        "primevideo spotify hulu twitch dazn bahamut tiktok", (
            "+.disneyplus.com", "+.disneypluscdn.com", "+.dssott.com",
            "+.max.com", "+.hbomax.com", "+.hbomaxcdn.com",
        )),
    ("bilibili", "BiliBili", "cn", "bilibili bilibili-cdn", ()),
    ("media-cn", "其他国内流媒体", "cn", "iqiyi youku douyin douyu huya tencent-tme", (
        "+.mgtv.com", "v.qq.com", "video.qq.com", "+.music.163.com", "+.music.126.net",
    )),
    ("steam-download", "Steam 下载", "cn", "", (
        "+.steamcontent.com", "steampipe.akamaized.net", "steampipe-kr.akamaized.net",
        "client-update.queniuqe.com", "dl.steam.clngaa.com", "st.dl.bscstorage.net",
        "st.dl.eccdnx.com", "st.dl.pinyuncloud.com", "lv.queniujq.cn",
        "xz.pphimalayanrt.com",
    )),
    ("steam-web", "Steam 商店和社区", "foreign", "", (
        "+.steampowered.com", "+.steamcommunity.com", "+.steamstatic.com",
        "+.steamusercontent.com", "+.steam-chat.com", "+.s.team",
        "steamstore-a.akamaihd.net", "steamcommunity-a.akamaihd.net",
        "steamcommunity-a.akamaihd.net.edgesuite.net", "steamuserimages-a.akamaihd.net",
        "steamusercontent-a.akamaihd.net", "steamcdn-a.akamaihd.net",
    )),
    ("ea", "EA", "foreign", "ea", ()),
    ("mihoyo-cn", "米哈游国内", "cn", "mihoyo-cn", ()),
    ("hoyoverse", "Hoyoverse 国外", "foreign", "hoyoverse", ()),
    ("hypergryph", "鹰角网络", "cn", "", (
        "+.hypergryph.com", "+.hycdn.cn", "+.gryphline.com",
    )),
    ("microsoft-system", "微软系统服务", "foreign", "", (
        "+.windowsupdate.com", "+.update.microsoft.com", "+.delivery.mp.microsoft.com",
        "+.dl.delivery.mp.microsoft.com", "+.do.dsp.mp.microsoft.com",
        "+.msftconnecttest.com", "+.msftncsi.com", "activation.sls.microsoft.com",
        "licensing.mp.microsoft.com", "displaycatalog.mp.microsoft.com",
        "purchase.mp.microsoft.com", "storecatalogrevocation.storequality.microsoft.com",
    )),
    ("google-system", "谷歌系统服务", "foreign", "google-play googlefcm", (
        "update.googleapis.com", "tools.google.com", "dl.google.com",
    )),
    ("apple-system", "Apple 系统服务", "foreign", "apple-update itunes", (
        "+.apps.apple.com", "+.push.apple.com",
    )),
    ("github", "GitHub", "foreign", "github", ()),
    ("microsoft", "微软软件服务", "foreign", "microsoft onedrive azure xbox", ()),
    ("google", "谷歌软件服务", "foreign", "google", ()),
    ("apple-software", "Apple 软件服务", "foreign", "icloud apple-music apple-tvplus", ()),
    ("apple", "Apple 软件服务", "foreign", "apple", ()),
    ("tencent", "腾讯系软件服务", "cn", "tencent", ()),
    ("domains-foreign", "节点选择", "foreign", "geolocation-!cn", ()),
    ("domains-cn", "DIRECT", "cn", "cn", ()),
]

# Exclude non-public IPv4 space even if the upstream country labels change.
SPECIAL_IPV4 = (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/29", "192.0.0.8/32",
    "192.0.0.170/31", "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15",
    "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
)


def download(urls, check=None, *, max_bytes=GEO_SIZE_LIMIT):
    failures = []
    for url in urls:
        try:
            request = Request(url, headers={"User-Agent": "AkiraNyx-Overwrite/1.0"})
            if url == GEO_HEAD and (token := os.environ.get("GEO_API_TOKEN")):
                request.add_unredirected_header("Authorization", f"Bearer {token}")
            with urlopen(request, timeout=45) as response:
                data = response.read(max_bytes + 1)
                length = response.headers.get("Content-Length")
                if length is not None and len(data) != int(length):
                    raise ValueError("Incomplete download or size limit exceeded")
                if len(data) > max_bytes:
                    raise ValueError(f"Download exceeds {max_bytes} bytes")
                if check is not None:
                    check(data)
                return data
        except (OSError, HTTPException, ValueError) as error:
            failures.append(f"{url}: {error}")
    raise RuntimeError("\n".join(failures))


def require_digest(expected, name):
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError(f"Invalid expected SHA-256 for {name}")
    return expected


def require_sha(data, expected, name):
    if hashlib.sha256(data).hexdigest() != require_digest(expected, name):
        raise ValueError(f"SHA-256 mismatch for {name}")


def require_commit(commit):
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Invalid MetaCubeX release commit")
    return commit


def geo_release_commit():
    def commit_from(raw):
        try:
            return require_commit(json.loads(raw)["object"]["sha"])
        except (TypeError, KeyError) as error:
            raise ValueError("Missing MetaCubeX release commit") from error

    return commit_from(download([GEO_HEAD], commit_from, max_bytes=16384))


def geo_download(name, commit, expected=None):
    urls = [path.format(commit=require_commit(commit)) + name for path in GEO_URLS]
    if expected is None:
        def checksum(raw):
            match = re.fullmatch(r"([0-9a-f]{64})\s+\*?" + re.escape(name) + r"\s*", raw.decode("ascii"))
            if not match:
                raise ValueError(f"Invalid upstream checksum for {name}")
            return match[1]

        expected = checksum(download([url + ".sha256sum" for url in urls], checksum, max_bytes=4096))
    return download(urls, lambda raw: require_sha(raw, expected, name))


def varint(data, position):
    value = 0
    for shift in range(0, 70, 7):
        if position >= len(data):
            raise ValueError("Truncated protobuf varint")
        byte = data[position]
        position += 1
        if shift == 63 and byte > 1:
            raise ValueError("Protobuf varint exceeds 64 bits")
        value |= (byte & 127) << shift
        if byte < 128:
            return value, position
    raise ValueError("Invalid protobuf varint")


def fields(data):
    data = memoryview(data)
    position = 0
    while position < len(data):
        tag, position = varint(data, position)
        number, wire_type = tag >> 3, tag & 7
        if not 1 <= number < (1 << 29):
            raise ValueError("Invalid protobuf field number")
        if wire_type == 0:
            value, position = varint(data, position)
        elif wire_type in (1, 2, 5):
            if wire_type == 2:
                size, position = varint(data, position)
            else:
                size = {1: 8, 5: 4}[wire_type]
            end = position + size
            if end > len(data):
                raise ValueError("Truncated protobuf record")
            value = data[position:end]
            position = end
        else:
            raise ValueError(f"Unexpected protobuf wire type {wire_type}")
        yield number, wire_type, value


def records(data):
    for number, wire_type, entry in fields(data):
        if (number, wire_type) != (1, 2):
            continue
        label, values = None, []
        for number, wire_type, value in fields(entry):
            if (number, wire_type) == (1, 2):
                label = bytes(value).decode().upper()
            elif (number, wire_type) == (2, 2):
                values.append(value)
        if not label:
            raise ValueError("Missing Geo data label")
        yield label, values


def geosite_entries(data, wanted):
    result = {}
    for label, entries in records(data):
        label = label.lower()
        if label in wanted:
            if label in result or not entries:
                raise ValueError(f"Empty or duplicate GeoSite category: {label}")
            result[label] = []
            for entry in entries:
                entry = {(number, wire): value for number, wire, value in fields(entry)}
                kind = entry.get((1, 0), 0)
                value = bytes(entry.get((2, 2), b"")).decode()
                if kind not in (0, 1, 2, 3) or not value or any(char in value for char in "\r\n"):
                    raise ValueError(f"Unsupported GeoSite entry in {label}")
                result[label].append((kind, value))
    if wanted - result.keys():
        raise ValueError(f"Missing GeoSite categories: {sorted(wanted - result.keys())}")
    if len(result["cn"]) < 50000 or len(result["geolocation-!cn"]) < 10000:
        raise ValueError("GeoSite appears truncated or is the lite dataset")
    return result


def ip_interval(network):
    network = IPv4Network(network)
    return int(network.network_address), int(network.broadcast_address)


def merge_intervals(intervals):
    result = []
    for start, end in sorted(intervals):
        if result and start <= result[-1][1] + 1:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def subtract_intervals(intervals, exclusions):
    result = []
    index = 0
    for start, end in intervals:
        while index < len(exclusions) and exclusions[index][1] < start:
            index += 1
        while index < len(exclusions) and exclusions[index][0] <= end:
            excluded_start, excluded_end = exclusions[index]
            if start < excluded_start:
                result.append((start, excluded_start - 1))
            if excluded_end >= end:
                start = end + 1
                break
            start = excluded_end + 1
            index += 1
        if start <= end:
            result.append((start, end))
    return result


def country_ranges(data):
    china, other = [], []
    reserved = [ip_interval(value) for value in SPECIAL_IPV4]
    countries = set()
    for label, entries in records(data):
        if label not in {"PRIVATE"} and not re.fullmatch("[A-Z]{2}", label):
            continue
        if label in {"AP", "EU", "UN", "XX", "ZZ"}:
            continue
        countries.add(label)
        target = reserved if label == "PRIVATE" else china if label == "CN" else other
        for entry in entries:
            entry = {(number, wire): value for number, wire, value in fields(entry)}
            address = entry.get((1, 2), b"")
            if len(address) == 16:
                continue
            if len(address) != 4:
                raise ValueError(f"Invalid GeoIP address length in {label}")
            prefix = entry.get((2, 0), 0)
            if not 1 <= prefix <= 32:
                raise ValueError(f"Invalid public IPv4 prefix in {label}: {prefix}")
            start = int.from_bytes(address, "big")
            size = 1 << (32 - prefix)
            if start % size:
                raise ValueError(f"Noncanonical GeoIP range in {label}")
            target.append((start, start + size - 1))
    if len(countries) < 150 or len(china) < 1000 or len(other) < 100000:
        raise ValueError("GeoIP appears truncated or is the lite dataset")

    reserved = merge_intervals(reserved)
    china = subtract_intervals(merge_intervals(china), reserved)
    foreign = subtract_intervals(merge_intervals(other), merge_intervals([*reserved, *china]))
    if not china or not foreign or subtract_intervals(foreign, china) != foreign:
        raise ValueError("Public IPv4 sets are empty or overlap")

    def cidrs(intervals):
        return [str(network) for start, end in intervals
                for network in summarize_address_range(IPv4Address(start), IPv4Address(end))]

    return cidrs(china), cidrs(foreign)


def provider(behavior, payload):
    if not payload:
        raise ValueError(f"Empty {behavior} provider")
    return {"type": "inline", "behavior": behavior, "payload": payload}


def domain_providers(geo):
    result, ordered = {}, []
    # Google Play's narrowly scoped download pattern otherwise loses to Youtube's
    # broad +.googlevideo.com match. Do not promote the rest of the Play domains.
    play_downloads = sorted({
        "DOMAIN-REGEX," + value for kind, value in geo["google-play"]
        if kind == 1 and value.endswith(r"\.googlevideo\.com$")
    })
    for name, policy, dns, labels, extras in SERVICES:
        simple, classical = set(), set()
        for label in labels.split():
            for kind, value in geo[label]:
                if label == "google-play" and kind == 1 and "DOMAIN-REGEX," + value in play_downloads:
                    continue
                if kind in (2, 3) and not any(char in value for char in "+*"):
                    simple.add(("+." if kind == 2 else "") + value.lower())
                else:
                    rule_type = ("DOMAIN-KEYWORD", "DOMAIN-REGEX", "DOMAIN-SUFFIX", "DOMAIN")[kind]
                    classical.add(f"{rule_type},{value}")
        simple.update(extras)
        names = []
        if simple:
            names.append(f"anx-{name}")
            result[names[-1]] = provider("domain", sorted(simple))
        if classical:
            names.append(f"anx-{name}-patterns")
            result[names[-1]] = provider("classical", sorted(classical))
        if name == "google-system" and play_downloads:
            names.append("anx-google-play-download-patterns")
            result[names[-1]] = provider("classical", play_downloads)
        if not names:
            raise ValueError(f"Empty domain service: {name}")
        ordered.append([names, policy, dns])
    return result, ordered


def telegram_ipv4(data, previous=(), *, allow_shrink=False):
    networks = {}
    for line in data.decode("utf-8-sig").splitlines():
        if line.strip():
            network = ip_network(line.strip())
            if network.version == 4:
                if not network.is_global or network.is_multicast:
                    raise ValueError(f"Non-public Telegram IPv4 range: {network}")
                networks.setdefault(network, None)
    if len(networks) < 5:
        raise ValueError("Telegram IPv4 list appears truncated")
    if previous and not allow_shrink:
        covered = merge_intervals([ip_interval(network) for network in networks])
        old = merge_intervals([ip_interval(network) for network in previous])
        removed = subtract_intervals(old, covered)
        if removed:
            count = sum(end - start + 1 for start, end in removed)
            example = IPv4Address(removed[0][0])
            raise ValueError(
                f"Telegram IPv4 coverage decreased by {count:,} addresses (first removed: {example}); "
                "the previous artifact was retained. Verify upstream before using --allow-telegram-shrink."
            )
    return [str(network) for network in networks]


def previous_telegram(path):
    if not path.exists():
        return []
    pattern = re.compile(r"^const buildData = (.+);$", re.MULTILINE)
    declarations = pattern.findall(path.read_text(encoding="utf-8"))
    if len(declarations) != 1:
        raise ValueError(f"Cannot read previous Telegram baseline from {path}")
    return json.loads(declarations[0])["providers"]["anx-telegram-ip"]["payload"]


def build(site, geoip, telegram, bootstrap):
    wanted = {label for _, _, _, labels, _ in SERVICES for label in labels.split()}
    providers, services = domain_providers(geosite_entries(site, wanted))
    china, foreign = country_ranges(geoip)
    providers["anx-telegram-ip"] = provider("ipcidr", telegram_ipv4(telegram))
    providers["anx-ip-foreign"] = provider("ipcidr", foreign)
    providers["anx-ip-cn"] = provider("ipcidr", china)
    sources = {name: hashlib.sha256(data).hexdigest() for name, data in (
        ("geosite.dat", site), ("geoip.dat", geoip), ("telegram-cidr.txt", telegram)
    )}
    return {"providers": providers, "services": services, "sources": sources, "bootstrap": bootstrap}


def atomic_write(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp",
                                mode="w", encoding="utf-8", newline="\n", delete=False) as file:
            temporary = Path(file.name)
            file.write(contents)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--geosite", type=Path)
    parser.add_argument("--geoip", type=Path)
    parser.add_argument("--telegram", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--bootstrap")
    lock_modes = parser.add_mutually_exclusive_group()
    lock_modes.add_argument("--source-lock", type=Path, metavar="PATH",
                            help="Write a replay manifest for the downloaded inputs")
    lock_modes.add_argument("--replay-sources", type=Path, metavar="PATH",
                            help="Rebuild using an existing replay manifest")
    parser.add_argument("--allow-telegram-shrink", action="store_true",
                        help="Accept a verified upstream reduction of the Telegram IPv4 ranges")
    args = parser.parse_args()
    if args.source_lock and (args.geoip or args.geosite):
        parser.error("--source-lock requires downloading both Geo files from one upstream commit")
    if args.source_lock and args.source_lock.resolve() == args.output.resolve():
        parser.error("The manifest and script output must be different paths")
    if args.replay_sources and (args.bootstrap is not None or args.allow_telegram_shrink):
        parser.error("--replay-sources preserves its original bootstrap and Telegram snapshot")
    if args.replay_sources and args.replay_sources.resolve() == args.output.resolve():
        parser.error("The manifest and script output must be different paths")

    if args.replay_sources:
        lock = json.loads(args.replay_sources.read_text(encoding="utf-8"))
        if lock["version"] != 1:
            raise ValueError("Unsupported source lock version")
        commit = require_commit(lock["geo_commit"])
        hashes = {name: require_digest(lock["sources"][name], name) for name in
                  ("geosite.dat", "geoip.dat", "telegram-cidr.txt")}
        bootstrap = lock["bootstrap"]
        if not isinstance(bootstrap, str):
            raise ValueError("Invalid bootstrap value in source lock")
        telegram = (args.telegram.read_bytes() if args.telegram else
                    base64.b64decode(lock["telegram_base64"], validate=True))
        require_sha(telegram, hashes["telegram-cidr.txt"], "telegram-cidr.txt")
    else:
        commit = geo_release_commit() if not (args.geosite and args.geoip) else None
        hashes = {}
        bootstrap = DEFAULT_BOOTSTRAP if args.bootstrap is None else args.bootstrap
        baseline = previous_telegram(OUTPUT)

        def check_telegram(raw):
            telegram_ipv4(raw, baseline, allow_shrink=args.allow_telegram_shrink)

        if args.telegram:
            telegram = args.telegram.read_bytes()
            check_telegram(telegram)
        else:
            telegram = download([TELEGRAM_CIDRS], check_telegram, max_bytes=TELEGRAM_SIZE_LIMIT)

    def geo_file(path, name):
        expected = hashes[name] if args.replay_sources else None
        if path:
            raw = path.read_bytes()
            if args.replay_sources:
                require_sha(raw, expected, name)
            return raw
        return geo_download(name, commit, expected)

    data = build(geo_file(args.geosite, "geosite.dat"), geo_file(args.geoip, "geoip.dat"),
                 telegram, bootstrap)
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    source = (ROOT / "override.template.js").read_text(encoding="utf-8")
    if source.count("/* BUILD_DATA */ null") != 1:
        raise ValueError("Invalid override template")
    result = source.replace("/* BUILD_DATA */ null", encoded)
    if args.source_lock:
        manifest = {
            "version": 1,
            "geo_commit": commit,
            "sources": data["sources"],
            "telegram_base64": base64.b64encode(telegram).decode("ascii"),
            "bootstrap": bootstrap,
        }
        atomic_write(args.source_lock, json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    atomic_write(args.output, result)
    print(f"{args.output} ({len(result.encode()):,} bytes)")


if __name__ == "__main__":
    main()
