import hashlib
import json
import os
import re
import unittest
from http.client import IncompleteRead
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import build


TELEGRAM = """91.108.56.0/22
91.108.4.0/22
91.108.8.0/22
91.108.16.0/22
91.108.12.0/22
149.154.160.0/20
""".encode()
SHRUNK = b"\n".join(TELEGRAM.splitlines()[:5]) + b"\n"
COMMIT = "a" * 40


def varint(value):
    encoded = bytearray()
    while value > 0x7f:
        encoded.append((value & 0x7f) | 0x80)
        value >>= 7
    return bytes(encoded) + bytes([value])


def length_field(number, data):
    return varint(number << 3 | 2) + varint(len(data)) + data


def text_field(number, text):
    return length_field(number, text.encode())


def integer_field(number, value):
    return varint(number << 3) + varint(value)


def response(data, length=None):
    result = BytesIO(data)
    result.headers = {"Content-Length": str(len(data) if length is None else length)}
    return result


def make_geosite():
    labels = sorted({label for _, _, _, item, _ in build.SERVICES for label in item.split()})
    records = []
    for label in labels:
        parts = [length_field(2, integer_field(1, 2) + text_field(2, f"{label}.example"))]
        if label in ("cn", "geolocation-!cn"):
            parts *= 50000 if label == "cn" else 10000
        if label == "google-play":
            parts.append(length_field(2, integer_field(1, 1) + text_field(
                2, r"^r+[0-9]+(---|\.)sn-(2x3|ni5|j5o)\w{5}\.googlevideo\.com$"
            )))
        if label == "youtube":
            parts.append(length_field(2, integer_field(1, 2) + text_field(2, "googlevideo.com")))
        records.append(length_field(1, b"".join(parts) + text_field(1, label.upper())))
    return b"".join(records)


def make_geoip():
    def range_entry(address):
        return length_field(2, length_field(1, address) + integer_field(2, 24))

    records = [length_field(1, text_field(1, "CN") + range_entry(b"\x0e\x00\x00\x00") * 1000)]
    labels = [chr(a) + chr(b) for a in range(ord("A"), ord("G")) for b in range(ord("A"), ord("Z") + 1)]
    labels = [item for item in labels if item not in {"CN", "AP", "EU"}]
    for index, label in enumerate(labels):
        records.append(length_field(1, text_field(1, label)
                                    + range_entry(bytes([65, index, 0, 0])) * 700))
    return b"".join(records)


class BuildTests(unittest.TestCase):
    def test_geo_api_auth_is_limited_to_the_release_ref(self):
        metadata = json.dumps({"object": {"sha": COMMIT}}).encode()
        with patch.dict(os.environ, {"GEO_API_TOKEN": "fixture-token"}), \
             patch.object(build, "urlopen", side_effect=lambda req, timeout: response(metadata)) as opened:
            self.assertEqual(build.geo_release_commit(), COMMIT)
            request = opened.call_args.args[0]
            self.assertEqual(request.get_header("Authorization"), "Bearer fixture-token")
            self.assertNotIn("Authorization", request.headers)  # Never forward on redirects.
            for url in (build.TELEGRAM_CIDRS, *(base.format(commit=COMMIT) + "geosite.dat"
                                               for base in build.GEO_URLS)):
                build.download([url])
                self.assertFalse(opened.call_args.args[0].has_header("Authorization"))
            os.environ["GEO_API_TOKEN"] = ""
            self.assertEqual(build.geo_release_commit(), COMMIT)
            self.assertFalse(opened.call_args.args[0].has_header("Authorization"))

    def test_download_switches_after_short_read_and_invalid_candidate(self):
        valid = b"expected"
        expected = hashlib.sha256(valid).hexdigest()
        for bad in (IncompleteRead(b"short", 13), response(b"short", 13), response(b"wrong")):
            with self.subTest(bad=bad):
                with patch.object(build, "urlopen", side_effect=[bad, response(valid)]) as opened:
                    result = build.download(["https://first.example/", "https://second.example/"],
                                            lambda actual: build.require_sha(actual, expected, "fixture"))
                    self.assertEqual(result, valid)
                    self.assertEqual(opened.call_count, 2)

    def test_geo_fields_can_be_reordered(self):
        domain = length_field(2, text_field(2, "example.test"))
        unknown_fixed32 = varint(10 << 3 | 5) + b"\x00" * 4
        data = text_field(10, "ignored") + length_field(
            1, domain + unknown_fixed32 + text_field(1, "CN")
        )
        [(label, entries)] = list(build.records(data))
        self.assertEqual(label, "CN")
        self.assertEqual([bytes(entry) for entry in entries], [text_field(2, "example.test")])
        with self.assertRaisesRegex(ValueError, "Truncated protobuf varint"):
            list(build.fields(b"\x80"))

    def test_telegram_coverage_rejects_removal_but_allows_equivalent_repacking(self):
        old = build.telegram_ipv4(TELEGRAM)
        with self.assertRaisesRegex(ValueError, "coverage decreased"):
            build.telegram_ipv4(SHRUNK, old)
        self.assertEqual(len(build.telegram_ipv4(SHRUNK, old, allow_shrink=True)), 5)
        splits = b"149.154.160.0/21\n149.154.168.0/21\n2001:67c:4e8::/48\n"
        self.assertEqual(len(build.telegram_ipv4(SHRUNK + splits, old)), 7)
        with self.assertRaisesRegex(ValueError, "appears truncated"):
            build.telegram_ipv4((TELEGRAM.splitlines()[0] + b"\n") * 7)


class EntrypointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.geo = {"geosite.dat": make_geosite(), "geoip.dat": make_geoip()}

    def test_generate_replay_and_reject_unsafe_telegram_shrink(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "override.template.js").write_text("const buildData = /* BUILD_DATA */ null;\n",
                                                       encoding="utf-8")
            output, manifest, replay = [root / name for name in ("output.js", "sources.json", "replay.js")]
            requests = []
            current_telegram = TELEGRAM

            def fake_open(request, timeout):
                url = request.full_url
                requests.append(url)
                if url == build.GEO_HEAD:
                    return response(json.dumps({"object": {"sha": COMMIT}}).encode())
                if url == build.TELEGRAM_CIDRS:
                    return response(current_telegram)
                for name, raw in self.geo.items():
                    first, second = [prefix.format(commit=COMMIT) + name for prefix in build.GEO_URLS]
                    if url == first + ".sha256sum":
                        return response(f"{hashlib.sha256(raw).hexdigest()}  {name}\n".encode())
                    if url == first:
                        return response(b"invalid copy")
                    if url == second:
                        return response(raw)
                self.fail(f"Unexpected upstream URI {url}")

            generate_args = ["build.py", "--source-lock", str(manifest)]
            with patch.object(build, "ROOT", root), patch.object(build, "OUTPUT", output), \
                 patch.object(build, "urlopen", side_effect=fake_open):
                with patch("sys.argv", generate_args):
                    build.main()
                saved = output.read_bytes()
                original_manifest = manifest.read_bytes()
                self.assertEqual(requests.count(build.GEO_HEAD), 1)
                contents = json.loads(saved.decode().removeprefix("const buildData = ").rstrip(";\n"))
                providers = contents["providers"]
                play = "anx-google-play-download-patterns"
                policies = {names[0]: index for index, (names, *_) in enumerate(contents["services"])}
                self.assertLess(policies["anx-youtube"], policies["anx-google-system"])
                self.assertIn(play, contents["services"][policies["anx-google-system"]][0])
                regex, = [entry.removeprefix("DOMAIN-REGEX,") for entry in providers[play]["payload"]]
                self.assertIsNotNone(re.fullmatch(regex, "r1---sn-2x3abcde.googlevideo.com"))
                self.assertIsNone(re.fullmatch(regex, "ordinary.googlevideo.com"))

                requests.clear()
                with patch("sys.argv", ["build.py", "--replay-sources", str(manifest), "--output", str(replay)]):
                    build.main()
                self.assertEqual(replay.read_bytes(), saved)
                self.assertTrue(requests)
                self.assertTrue(all(COMMIT in url for url in requests))
                self.assertFalse(any(url.endswith(".sha256sum") for url in requests))

                current_telegram = SHRUNK
                with patch("sys.argv", generate_args):
                    with self.assertRaisesRegex(RuntimeError, "coverage decreased"):
                        build.main()
                self.assertEqual(output.read_bytes(), saved)
                self.assertEqual(manifest.read_bytes(), original_manifest)
                with patch("sys.argv", [*generate_args, "--allow-telegram-shrink"]):
                    build.main()
                self.assertNotEqual(output.read_bytes(), saved)


if __name__ == "__main__":
    unittest.main()
