#!/usr/bin/env python3
"""Synthetic end-to-end test of build-places.py.

Generates a tiny GeoNames-shaped input in a temporary folder (deterministic, nothing is
downloaded and no GeoNames data is committed), runs the build twice and checks the output:
the file set (45 packs), the manifest, the places per level, the localized names, the key of
format v3, the choice of the Chinese tags, the Traditional to Simplified conversion (synthetic mapping),
the Romanian letters, and that two runs give the same bytes.

    python3 -I scripts/test_build.py
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "build-places.py")
LEVELS = ["15000", "5000", "1000", "500", "all"]
LANGS = ["en", "de", "es", "fr", "it", "nl", "pt", "pl", "hu", "ro", "zh"]
EXPECTED_ENTRIES = {"15000": 3, "5000": 3, "1000": 5, "500": 6, "all": 7}


def row(gid, name, lat, lon, fclass, fcode, cc, admin1, pop):
    cols = [str(gid), name, name, "", lat, lon, fclass, fcode, cc, "", admin1, "", "", "", str(pop), "", "", "", "2020-01-01"]
    return "\t".join(cols)


def make_input(work: str) -> None:
    rows = [
        row(2950157, "Berlin", "52.5", "13.4", "A", "ADM1", "DE", "16", 3426354),
        row(2951839, "Bavaria", "48.9", "11.4", "A", "ADM1", "DE", "02", 12843514),
        row(5128638, "New York", "43.0", "-75.5", "A", "ADM1", "US", "NY", 19378102),
        row(2950159, "Berlin", "52.52437", "13.41053", "P", "PPLC", "DE", "16", 3426354),
        row(2867714, "Munich", "48.13743", "11.57549", "P", "PPLA", "DE", "02", 1260391),
        row(5128581, "New York City", "40.71427", "-74.00597", "P", "PPL", "US", "NY", 8175133),
        row(7000001, "Dorf", "48.2", "11.2", "P", "PPL", "DE", "02", 0),
        row(7000002, "Kleinstadt", "48.3", "11.3", "P", "PPL", "DE", "02", 2000),
        row(7000003, "Weiler", "48.4", "11.1", "P", "PPL", "DE", "02", 700),
        row(7000004, "Amtssitz", "48.5", "11.0", "P", "PPLA3", "DE", "02", 0),
        row(7000005, "Ortsteil", "52.6", "13.5", "P", "PPLX", "DE", "16", 0),
        row(7000006, "Wuestung", "48.6", "11.6", "P", "PPLQ", "DE", "02", 0),
        row(7000007, "Fluss", "48.7", "11.7", "H", "STM", "DE", "02", 0),
    ]
    alternates = [
        (1, 2867714, "de", "München", 1), (2, 2867714, "es", "Múnich", 1),
        (3, 2867714, "pt", "Munique", 1), (4, 5128581, "de", "New York City", 1),
        (5, 5128581, "de", "New York", 1), (6, 2951839, "de", "Bayern", 1),
        (7, 2951839, "fr", "Bavière", 1), (8, 5128638, "de", "New York", 1),
        (9, 2867714, "fr", "Munich", 0),
        (10, 2867714, "pl", "Monachium", 1), (11, 2867714, "hu", "M\u00fcnchen", 1),
        # Romanian: cedilla letters become comma-below letters
        (12, 2867714, "ro", "\u0162ara \u015eco\u0163ii", 1),
        # Chinese: a plain preferred name loses against a Simplified tag, Traditional tags are never used
        (13, 2867714, "zh", "plain-zh", 1), (14, 2867714, "zh-Hant", "hant", 1), (15, 2867714, "zh-CN", "\u7d10cn", 0),
        (16, 2867714, "zh-Hans", "hans", 0), (17, 2867714, "zh-TW", "tw", 1),
        (18, 2950159, "zh", "plain-berlin", 0), (19, 2950159, "zh-TW", "tw-berlin", 1),
        (20, 5128581, "zh-Hant", "hant-only", 1), (21, 5128581, "zh-HK", "hk-only", 1),
        # plain zh is converted: one variant is mapped, a character that lists itself or has two variants is not
        (24, 5128581, "zh", "\u7d10\u7d04\u5e02\u4e7e\u6a21\u862d\u7459", 1),
        (22, 2951839, "zh", "plain-bavaria", 1), (23, 2951839, "zh-SG", "sg-bavaria", 1),
    ]
    with zipfile.ZipFile(os.path.join(work, "allCountries.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("allCountries.txt", (2020, 1, 1, 0, 0, 0)), "\n".join(rows) + "\n")
    with open(os.path.join(work, "admin1CodesASCII.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("DE.16\tBerlin\tBerlin\t2950157\nDE.02\tBavaria\tBavaria\t2951839\nUS.NY\tNew York\tNew York\t5128638\n")
    lines = [f"{a}\t{g}\t{lang}\t{name}\t{pref}\t\t\t\t\t" for a, g, lang, name, pref in alternates]
    with zipfile.ZipFile(os.path.join(work, "alternateNamesV2.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("alternateNamesV2.txt", (2020, 1, 1, 0, 0, 0)), "\n".join(lines) + "\n")
    # A synthetic Unihan: 7D10 -> 7EBD, 7D04 -> 7EA6, 4E7E has two variants, 6A21 lists only itself,
    # 862D has a second variant outside the BMP (ignored), 7459 has only one (not mapped).
    variants = ["# comment", "U+7D10\tkSimplifiedVariant\tU+7EBD", "U+7D04\tkSimplifiedVariant\tU+7EA6",
                "U+4E7E\tkSimplifiedVariant\tU+5E72 U+4E7E", "U+6A21\tkSimplifiedVariant\tU+6A21",
                "U+7D10\tkTraditionalVariant\tU+9999", "U+862D\tkSimplifiedVariant\tU+5170 U+2C795",
                "U+7459\tkSimplifiedVariant\tU+30878"]
    with zipfile.ZipFile(os.path.join(work, "Unihan.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("Unihan_Variants.txt", (2020, 1, 1, 0, 0, 0)), "\n".join(variants) + "\n")
    # Without this file the script would ask geonames.org for the date of the dump.
    with open(os.path.join(work, "allCountries.zip.lastmodified"), "w", encoding="ascii") as f:
        f.write("Mon, 02 Nov 2026 03:04:05 GMT")


def build(work: str, out: str) -> dict:
    with open(os.path.join(work, "Unihan.zip"), "rb") as f:
        unihan = hashlib.sha256(f.read()).hexdigest()
    subprocess.run([sys.executable, "-I", SCRIPT, "--work", work, "--out", out, "--unihan-sha256", unihan], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(os.path.join(out, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)


def read_pack(path: str) -> dict:
    with gzip.open(path, "rb") as f:
        raw = f.read()
    h = struct.unpack_from("<4sHHIIIIIIIIIIIII", raw, 0)
    pack = dict(zip(["magic", "version", "flags", "minPop", "date", "n", "admin1", "localized", "langs", "langOff",
                     "cellOff", "entryOff", "adminOff", "locOff", "namesOff", "namesSize"], h))
    assert pack["magic"] == b"GLPL" and pack["version"] == 3 and pack["flags"] == 0, pack
    assert pack["namesOff"] + pack["namesSize"] == len(raw), "sections do not fill the file"
    pack["raw"] = raw
    return pack


def blob_string(pack: dict, offset: int) -> str:
    base = pack["namesOff"] + offset
    (length,) = struct.unpack_from("<H", pack["raw"], base)
    return pack["raw"][base + 2:base + 2 + length].decode("utf-8")


def localized(pack: dict) -> list[tuple[int, int, str]]:
    """(target, language index, name) of every localized record."""
    result = []
    for i in range(pack["localized"]):
        key, off = struct.unpack_from("<II", pack["raw"], pack["locOff"] + 8 * i)
        result.append((key >> 4, key & 15, blob_string(pack, off)))
    return result


def entry_names(pack: dict) -> list[str]:
    names = []
    for i in range(pack["n"]):
        off = struct.unpack_from("<I", pack["raw"], pack["entryOff"] + 16 * i + 12)[0]
        names.append(blob_string(pack, off))
    return names


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="glacier-geodata-test-") as tmp:
        work = os.path.join(tmp, "work")
        os.makedirs(work)
        make_input(work)
        manifest = build(work, os.path.join(tmp, "out1"))
        again = build(work, os.path.join(tmp, "out2"))
        assert manifest == again, "two runs differ"

        out = os.path.join(tmp, "out1")
        packs = ["places-15000.bin.gz"] + [f"places-{lv}-{lang}.bin.gz" for lv in LEVELS[1:] for lang in LANGS]
        assert sorted(os.listdir(out)) == sorted(packs + ["manifest.json"]), sorted(os.listdir(out))
        assert manifest["formatVersion"] == 3 and manifest["dataDate"] == "2026-11-02", manifest["dataDate"]
        assert len(packs) == 45 and [p["file"] for p in manifest["packs"]] == packs
        for p in manifest["packs"]:
            path = os.path.join(out, p["file"])
            with open(path, "rb") as f:
                data = f.read()
            assert hashlib.sha256(data).hexdigest() == p["sha256"], p["file"]
            assert len(data) == p["gzSize"], p["file"]
            with open(os.path.join(tmp, "out2", p["file"]), "rb") as f:
                assert f.read() == data, f"{p['file']} differs between runs"
            level = str(p["level"]) if p["level"] != "all" else "all"
            assert p["entries"] == EXPECTED_ENTRIES[level], (p["file"], p["entries"])
            assert (p["language"] is None) == (p["file"] == "places-15000.bin.gz"), p["file"]
            pack = read_pack(path)
            assert pack["n"] == p["entries"] and pack["langs"] == (11 if p["language"] is None else 1)

        bundled = read_pack(os.path.join(out, "places-15000.bin.gz"))
        assert sorted(entry_names(bundled)) == ["Berlin", "Munich", "New York City"], entry_names(bundled)
        names = {(t, li): n for t, li, n in localized(bundled)}
        munich = entry_names(bundled).index("Munich")
        assert names[(munich, 1)] == "München" and names[(munich, 2)] == "Múnich"
        assert names[(munich, 6)] == "Munique" and (munich, 3) not in names, "colloquial fr name must be ignored"
        # the first preferred name of a place wins
        assert names[(munich, 7)] == "Monachium" and names[(munich, 8)] == "M\u00fcnchen"
        assert names[(munich, 9)] == "\u021aara \u0218co\u021bii", "ro must use comma-below letters"
        assert names[(munich, 10)] == "\u7d10cn", "first Simplified row wins over plain zh, tagged names are not converted"
        berlin = entry_names(bundled).index("Berlin")
        assert names[(berlin, 10)] == "plain-berlin", "plain zh is used without a Simplified tag"
        new_york = entry_names(bundled).index("New York City")
        assert names[(new_york, 10)] == "\u7ebd\u7ea6\u5e02\u4e7e\u6a21\u5170\u7459", "Traditional tags are ignored, plain zh is converted"
        bavaria = len(entry_names(bundled))  # regions follow the places, sorted by (country, code): DE.02 first
        assert names[(bavaria, 10)] == "sg-bavaria" and names[(bavaria, 1)] == "Bayern", names
        assert len(localized(bundled)) == 12, localized(bundled)
        # the key of v3 has 4 language bits: a 16th index would still fit, the last of 11 is 10
        assert max(li for _, li, _ in localized(bundled)) == 10

        german = read_pack(os.path.join(out, "places-5000-de.bin.gz"))
        assert german["langs"] == 1 and sorted(n for _, _, n in localized(german)) == ["Bayern", "München"]
        chinese = read_pack(os.path.join(out, "places-5000-zh.bin.gz"))
        assert chinese["langs"] == 1 and sorted(n for _, _, n in localized(chinese)) == ["plain-berlin", "sg-bavaria", "\u7d10cn", "\u7ebd\u7ea6\u5e02\u4e7e\u6a21\u5170\u7459"]
        assert {li for _, li, _ in localized(chinese)} == {0}, "single-language packs use index 0"
    print("ok")


if __name__ == "__main__":
    main()
