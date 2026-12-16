#!/usr/bin/env python3
"""Builds the offline place-name packs of Glacier (places-*.bin.gz) from GeoNames.

This script lives in Glacier-Jellyfin/glacier-geodata. The `Geodata` workflow of that repository runs it and
publishes the result as a release such as geodata-2026-11. The app (Glacier-Jellyfin/glacier-androidtv) pins a release
with its own scripts/geodata/pin-release.py. The binary format is specified in docs/FORMAT.md.

A pack lists places of GeoNames of feature class P, with the name of the first-order
administrative region (admin1) and the names of place and region in English, German,
Spanish, French, Italian, Dutch, Portuguese, Polish, Hungarian, Romanian and Simplified Chinese. The app finds the nearest place of a
coordinate in it. Countries are not stored, the app localizes them through java.util.Locale.

To keep downloads small, the app downloads only the pack of its UI language:
  - level 15000 is ONE pack with all eleven languages (places-15000.bin.gz). It is shipped in the
    APK and never downloaded;
  - every other level (5000, 1000, 500, all) is written once per language, as
    places-<level>-<language>.bin.gz (places-1000-de.bin.gz), 11 files per level. Each is a
    normal v3 pack whose language table holds just that one language (languageCount 1,
    language index 0) and whose localized records are only that language's.
The place lists of all packs of a level are identical, only the names differ.

Which places a level holds (90.6 % of the class P rows have population 0, so the population
alone would drop almost every small place):
  - 15000 and 5000: class P with a population of at least N, or a national or first or
    second order administrative seat (feature codes PPLC, PPLA, PPLA2) whatever its
    population;
  - 1000 and 500: class P with a population of at least N, or an administrative seat of
    any order (PPLC, PPLA, PPLA2, PPLA3, PPLA4, PPLG) whatever its population;
  - "all": every class P row, without the population filter;
  - always left out: PPLX (section of a populated place), PPLH (historical), PPLQ
    (abandoned), PPLW (destroyed) and PPLCH (former capital).
  - "all-plx" (only to measure, written to <out>/experimental/, not in the manifest): like
    "all" but with PPLX kept.

Data: GeoNames (https://www.geonames.org, CC BY 4.0): allCountries.zip,
admin1CodesASCII.txt and alternateNamesV2.zip, and Unihan.zip of Unicode (kSimplifiedVariant, to turn
Traditional Chinese names into Simplified; fixed version and SHA-256 in this script), downloaded into
--work if not yet there and streamed from the zips (nothing is extracted). Python 3 standard library only. The "all"
level needs a few GB of memory.

    python3 -I scripts/build-places.py --work ~/.cache/glacier-geodata --out build/geodata
        [--levels 15000,5000,1000,500,all] [--stats] [--stats-file FILE]

--levels builds only these levels (all their files), for a test run or a refresh of one level.

Writes the packs (deterministic: same input, same bytes), manifest.json (formatVersion 3, one
entry per file with level, language (null for the multilingual pack), file, entries, rawSize,
gzSize, sha256) and, with --stats, stats.json, and prints the Kotlin lines for the app's table
of pinned packs (level = 0 stands for "all"). The app's pin-release.py writes that table itself
from the attested manifest, so the printed lines are only for a look.
"""
from __future__ import annotations

import argparse
import datetime
import email.utils
import gzip
import hashlib
import io
import json
import lzma
import os
import struct
import sys
import time
import unicodedata
import urllib.request
import zipfile
import zlib
from decimal import ROUND_HALF_UP, Decimal

BASE_URL = "https://download.geonames.org/export/dump/"
FILES = ("allCountries.zip", "admin1CodesASCII.txt", "alternateNamesV2.zip")
# Unihan of a fixed Unicode version, checked against a constant: the Traditional to Simplified table of "zh".
UNIHAN_FILE = "Unihan.zip"
UNIHAN_URL = "https://www.unicode.org/Public/17.0.0/ucd/Unihan.zip"
UNIHAN_SHA256 = "f7a48b2b545acfaa77b2d607ae28747404ce02baefee16396c5d2d7a8ef34b5e"
# Characters with several BMP variants in Unihan that the rule of read_simplified leaves alone, set by hand.
# 線 lists 线 and the old form 缐.
SIMPLIFIED_OVERRIDES = {"\u7dda": "\u7ebf"}
USER_AGENT = "glacier-geodata-build/1.0"
# The order is the language index in a pack of level 15000. Only append, so that old indexes stay.
LANGS = ("en", "de", "es", "fr", "it", "nl", "pt", "pl", "hu", "ro", "zh")
LANG_BITS = 4  # language index bits of a localized key, at most 1 << LANG_BITS languages
FORMAT_VERSION = 3
# GeoNames tags of Chinese names. Plain "zh" mixes Simplified and Traditional, so a name with one of the
# Simplified tags wins over a plain "zh" name. Traditional tags (zh-Hant, zh-TW, zh-HK, zh-MO) are never used.
ZH_SIMPLIFIED_TAGS = ("zh-Hans", "zh-CN", "zh-SG", "zh-MY")
# Romanian: GeoNames mostly has the cedilla letters (s, t with cedilla), the language uses comma below.
RO_COMMA_BELOW = str.maketrans({"\u015f": "\u0219", "\u0163": "\u021b", "\u015e": "\u0218", "\u0162": "\u021a"})
EXCLUDED_CODES = {"PPLX", "PPLH", "PPLQ", "PPLW", "PPLCH"}
ALWAYS_EXCLUDED = {"PPLH", "PPLQ", "PPLW", "PPLCH"}
SEAT_CODES_HIGH = {"PPLC", "PPLA", "PPLA2"}  # levels 15000 and 5000
SEAT_CODES_ALL = SEAT_CODES_HIGH | {"PPLA3", "PPLA4", "PPLG"}  # levels 1000 and below
ALL = "all"
ALL_WITH_PLX = "all-plx"  # experimental, only measured
BUNDLED = "15000"  # the one multilingual pack, shipped in the APK
DEFAULT_LEVELS = "15000,5000,1000,500,all"
MANIFEST_VERSION = 3
NO_ADMIN1 = 0xFFFF
CELLS = 180 * 360
HEADER_SIZE = 64
MAX_LAT_I = 8999999  # 89.99999 degrees in 1e-5 units

ENTRY = struct.Struct("<ii2sHI")
ADMIN = struct.Struct("<2sHI")
PAIR = struct.Struct("<II")


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, target: str) -> None:
    log(f"downloading {url}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    part = target + ".part"
    with urllib.request.urlopen(request, timeout=60) as response, open(part, "wb") as out:
        modified = response.headers.get("Last-Modified")
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    os.replace(part, target)
    if modified:
        with open(target + ".lastmodified", "w", encoding="ascii") as f:
            f.write(modified)


def fetch_all(work: str, unihan_sha256: str = UNIHAN_SHA256) -> dict[str, str]:
    """Downloads the missing input files into work. Unihan.zip must match unihan_sha256, whether it is
    downloaded now or was there before (a bad download is deleted)."""
    os.makedirs(work, exist_ok=True)
    paths = {}
    for name in FILES + (UNIHAN_FILE,):
        path = os.path.join(work, name)
        if not os.path.exists(path):
            download(UNIHAN_URL if name == UNIHAN_FILE else BASE_URL + name, path)
        paths[name] = path
    actual = sha256_of(paths[UNIHAN_FILE])
    if actual != unihan_sha256:
        if os.path.exists(paths[UNIHAN_FILE] + ".lastmodified"):
            os.remove(paths[UNIHAN_FILE] + ".lastmodified")
        raise SystemExit(f"{paths[UNIHAN_FILE]} has SHA-256 {actual}, expected {unihan_sha256}. Delete it and retry.")
    return paths


def read_simplified(path: str) -> dict[int, str]:
    """Traditional to Simplified, one character each, from kSimplifiedVariant of Unihan_Variants.txt.

    A character is mapped only if it has exactly one variant that is not itself. A character that lists
    itself (valid in both scripts) or several variants (ambiguous) stays as it is. Variants outside the
    BMP (rare characters of the extension planes, such as the second variant of 蘭 and 開, and the only
    one of 瑙 that is valid as it is) are ignored first. Unihan lists the mapping one way (Traditional
    to Simplified), so no reverse step is needed. SIMPLIFIED_OVERRIDES is applied last.
    """
    table: dict[int, str] = {}
    with zipfile.ZipFile(path) as z, z.open("Unihan_Variants.txt") as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8", newline="\n"):
            f = line.rstrip("\n").split("\t")
            if len(f) < 3 or f[1] != "kSimplifiedVariant" or not f[0].startswith("U+"):
                continue
            source = int(f[0][2:], 16)
            targets = [int(t.split("<")[0][2:], 16) for t in f[2].split()]
            if source > 0xFFFF:
                continue
            targets = [t for t in targets if t <= 0xFFFF]
            if len(targets) == 1 and targets[0] != source:
                table[source] = chr(targets[0])
    for char, simple in SIMPLIFIED_OVERRIDES.items():
        table[ord(char)] = simple
    return table


def data_date(path: str) -> int:
    """yyyymmdd of the dump: the Last-Modified of allCountries.zip, else today (UTC)."""
    header = None
    sidecar = path + ".lastmodified"
    if os.path.exists(sidecar):
        with open(sidecar, encoding="ascii") as f:
            header = f.read().strip()
    else:
        try:
            request = urllib.request.Request(BASE_URL + "allCountries.zip", method="HEAD",
                                             headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=30) as response:
                header = response.headers.get("Last-Modified")
            if header:
                with open(sidecar, "w", encoding="ascii") as f:
                    f.write(header)
        except OSError:
            header = None
    try:
        when = email.utils.parsedate_to_datetime(header).astimezone(datetime.timezone.utc)
    except (TypeError, ValueError):
        when = datetime.datetime.now(datetime.timezone.utc)
    return when.year * 10000 + when.month * 100 + when.day


def e5(text: str) -> int:
    """Degrees to 1e-5 units, rounded half away from zero."""
    return int((Decimal(text) * 100000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def wanted_place(code: str, pop: int, level: str) -> bool:
    """Does a place with this feature code and population belong to the pack of this level?"""
    if level == ALL_WITH_PLX:
        return code not in ALWAYS_EXCLUDED
    if level == ALL:
        return code not in EXCLUDED_CODES
    seats = SEAT_CODES_HIGH if int(level) >= 5000 else SEAT_CODES_ALL
    return code not in EXCLUDED_CODES and (pop >= int(level) or code in seats)


def read_places(path: str, levels: list[str]):
    """First pass: the places of any level and the class P counts for the statistics.

    A place is (geonameid, name, lat, lon, country, admin1 code, population, feature code),
    the short strings shared.
    """
    places = []
    counts = {"p_total": 0, "p_total_de": 0, "p_pop0": 0, "p_pop0_de": 0}
    per_country: dict[str, int] = {}
    adm1_names: dict[int, str] = {}
    intern: dict[str, str] = {}
    with zipfile.ZipFile(path) as z, z.open("allCountries.txt") as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8", newline="\n"):
            f = line.rstrip("\n").split("\t")
            if len(f) >= 15 and f[6] == "A" and f[7] == "ADM1":
                adm1_names[int(f[0])] = f[1]
            if len(f) < 15 or f[6] != "P":
                continue
            cc = f[8]
            pop = int(f[14]) if f[14] else 0
            counts["p_total"] += 1
            per_country[cc] = per_country.get(cc, 0) + 1
            if cc == "DE":
                counts["p_total_de"] += 1
            if pop == 0:
                counts["p_pop0"] += 1
                if cc == "DE":
                    counts["p_pop0_de"] += 1
            code = f[7]
            if any(wanted_place(code, pop, lv) for lv in levels):
                short = [intern.setdefault(v, v) for v in (cc, f[10], code)]
                places.append((int(f[0]), f[1], e5(f[4]), e5(f[5]), short[0], short[1], pop, short[2]))
    return places, counts, per_country, adm1_names


def read_admin1(path: str) -> dict[tuple[str, str], tuple[str, int]]:
    table = {}
    with open(path, encoding="utf-8", newline="\n") as f:
        for line in f:
            c = line.rstrip("\n").split("\t")
            if len(c) < 4 or "." not in c[0]:
                continue
            country, code = c[0].split(".", 1)
            table[(country, code)] = (c[1], int(c[3]))
    return table


# GeoNames language tag -> (language index, specific). "specific" is True for the Simplified Chinese tags,
# whose names win over a plain "zh" name.
ALTERNATE_TAGS = {lang: (i, False) for i, lang in enumerate(LANGS)}
ALTERNATE_TAGS.update({tag: (LANGS.index("zh"), True) for tag in ZH_SIMPLIFIED_TAGS})


def read_alternates(path: str, wanted: set[int], preferred_only: set[int],
                    simplified: dict[int, str]) -> dict[int, str]:
    """Localized name per key geonameid * 16 + language index, chosen by the rules of the pack.

    Per (id, language): the first isPreferredName=1 row that is not historic or colloquial,
    else the first row that is not short, colloquial or historic. For the ids in
    preferred_only (the admin1 regions) only the first rule applies.

    Chinese: the rules above run separately for the Simplified tags (ZH_SIMPLIFIED_TAGS, together as one
    group) and for plain "zh". A name of the Simplified group wins, else the plain "zh" name is used.
    Traditional tags are not read. The chosen plain "zh" names (and only these) are converted to Simplified
    with the table `simplified` (read_simplified): plain "zh" mixes both scripts. Names of the Simplified
    group are already Simplified and stay as they are.
    Romanian: the cedilla letters are replaced by the comma-below letters.
    """
    groups = [({}, {}), ({}, {})]  # [plain, specific] x (preferred, fallback)
    ro = LANGS.index("ro")
    with zipfile.ZipFile(path) as z, z.open("alternateNamesV2.txt") as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8", newline="\n"):
            f = line.rstrip("\n").split("\t")
            if len(f) < 4 or not f[3]:
                continue
            tag = ALTERNATE_TAGS.get(f[2])
            if tag is None:
                continue
            li, specific = tag
            gid = int(f[1])
            if gid not in wanted:
                continue
            f += [""] * (8 - len(f))
            if f[6] == "1" or f[7] == "1":  # colloquial or historic
                continue
            name = f[3].translate(RO_COMMA_BELOW) if li == ro else f[3]
            preferred, fallback = groups[specific]
            key = (gid << LANG_BITS) | li
            if f[4] == "1":
                preferred.setdefault(key, name)
            elif f[5] != "1" and gid not in preferred_only:
                fallback.setdefault(key, name)
    chosen: dict[int, str] = {}
    chosen.update(groups[0][1])
    chosen.update(groups[0][0])
    zh = LANGS.index("zh")
    for key, name in chosen.items():
        if key & ((1 << LANG_BITS) - 1) == zh:
            chosen[key] = name.translate(simplified)
    chosen.update(groups[1][1])  # the specific names override
    chosen.update(groups[1][0])
    return chosen


class Blob:
    """The name blob. With a parent, new strings continue behind the parent's bytes and strings the parent has
    are reused, so the packs of a level share the names of its places without copying them."""

    def __init__(self, parent: "Blob | None" = None) -> None:
        self.parent = parent
        self.start = len(parent.data) + parent.start if parent else 0
        self.data = bytearray()
        self.offsets: dict[str, int] = {}

    def find(self, text: str) -> int | None:
        offset = self.offsets.get(text)
        if offset is None and self.parent is not None:
            return self.parent.find(text)
        return offset

    def add(self, text: str) -> int:
        offset = self.find(text)
        if offset is None:
            encoded = text.encode("utf-8")
            if len(encoded) > 0xFFFF:
                encoded = encoded[:0xFFFF].decode("utf-8", "ignore").encode("utf-8")
            offset = self.start + len(self.data)
            self.data += struct.pack("<H", len(encoded)) + encoded
            self.offsets[text] = offset
        return offset

    def to_bytes(self) -> bytes:
        return (self.parent.to_bytes() if self.parent else b"") + bytes(self.data)


def cell_of(lat_i: int, lon_i: int) -> int:
    lat_i = max(-9000000, min(MAX_LAT_I, lat_i))
    if lon_i >= 18000000:
        lon_i -= 36000000
    return ((lat_i // 100000) + 90) * 360 + (lon_i // 100000) + 180


def cc_bytes(cc: str) -> bytes:
    return cc.encode("ascii") if len(cc) == 2 and cc.isascii() else b"\0\0"


def ascii_fold(text: str) -> str:
    """The text without accents ("Baden-Wurttemberg" for "Baden-Württemberg"): the English names of GeoNames are
    often just this, and a region must not lose its umlaut to it. Measured at level 5000: it drops no name of pl, hu,
    ro or zh, because those names are never the plain ASCII spelling of the English one."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def has_admin1(p, admin1_table) -> bool:
    return p[5] not in ("", "00") and (p[4], p[5]) in admin1_table


class Level:
    """What the packs of one level share: the places in order, their regions, the cell index, the entry and region
    tables and the first part of the name blob (names of places and regions)."""

    def __init__(self, level, places, admin1_table) -> None:
        self.level = level
        chosen = [p for p in places if wanted_place(p[7], p[6], level)]
        # one integer per place: cell, latitude, longitude, geonameid; sorted indexes into chosen
        keys = [(cell_of(p[2], p[3]) << 100) | ((p[2] + 9000000) << 75) | ((p[3] + 18000000) << 50) | p[0]
                for p in chosen]
        order = sorted(range(len(chosen)), key=keys.__getitem__)
        self.entries = [chosen[i] for i in order]
        cells = [keys[i] >> 100 for i in order]
        del chosen, keys, order
        n = self.n = len(self.entries)

        self.used = sorted({(p[4], p[5]) for p in self.entries if has_admin1(p, admin1_table)})
        self.admin1_table = admin1_table
        admin1_index = {key: i for i, key in enumerate(self.used)}
        if len(self.used) >= NO_ADMIN1 or n + len(self.used) >= 1 << (32 - LANG_BITS):
            raise SystemExit("pack too large for format v3")

        self.blob = Blob()
        entry_names = [self.blob.add(p[1]) for p in self.entries]
        admin_names = [self.blob.add(admin1_table[key][0]) for key in self.used]

        counts = [0] * (CELLS + 1)
        for c in cells:
            counts[c + 1] += 1
        for c in range(CELLS):
            counts[c + 1] += counts[c]
        del cells
        self.cell_index = struct.pack(f"<{CELLS + 1}I", *counts)
        self.entry_bytes = b"".join(
            ENTRY.pack(p[2], p[3], cc_bytes(p[4]),
                       admin1_index[(p[4], p[5])] if has_admin1(p, admin1_table) else NO_ADMIN1, entry_names[i])
            for i, p in enumerate(self.entries))
        self.admin_bytes = b"".join(ADMIN.pack(cc_bytes(key[0]), 0, admin_names[j])
                                    for j, key in enumerate(self.used))


def pack_languages(level: str) -> list[list[str]]:
    """The language tables of the files of a level: all languages in one file (15000), else one file per language."""
    return [list(LANGS)] if level == BUNDLED else [[lang] for lang in LANGS]


def pack_name(level: str, languages: list[str]) -> str:
    return f"places-{level}.bin.gz" if len(languages) > 1 else f"places-{level}-{languages[0]}.bin.gz"


def build_pack(shared: Level, alternates, date, languages: list[str]):
    """Returns (raw pack bytes, info dict for the statistics) of the pack that holds [languages]."""
    level = shared.level
    entries, used, admin1_table, n = shared.entries, shared.used, shared.admin1_table, shared.n
    columns = [LANGS.index(lang) for lang in languages]  # the language of a table index in the alternates
    blob = Blob(shared.blob)

    localized = []  # (key, name)
    for i, p in enumerate(entries):
        for li, source in enumerate(columns):
            name = alternates.get((p[0] << LANG_BITS) | source)
            if name is not None and name != p[1]:
                localized.append(((i << LANG_BITS) | li, name))
    for j, key in enumerate(used):
        base, gid = admin1_table[key]
        for li, source in enumerate(columns):
            name = alternates.get((gid << LANG_BITS) | source)
            if name is not None and name != base and name != ascii_fold(base):
                localized.append((((n + j) << LANG_BITS) | li, name))
    localized.sort(key=lambda r: r[0])
    localized_offsets = [(key, blob.add(name)) for key, name in localized]
    del localized
    names = blob.to_bytes()
    if len(names) >= 1 << 32:
        raise SystemExit("name blob too large for format v3")

    language_table = b"".join(lang.encode("ascii") + b"\0\0" for lang in languages)
    localized_bytes = b"".join(PAIR.pack(k, o) for k, o in localized_offsets)

    languages_off = HEADER_SIZE
    cell_off = languages_off + len(language_table)
    entries_off = cell_off + len(shared.cell_index)
    admin_off = entries_off + len(shared.entry_bytes)
    localized_off = admin_off + len(shared.admin_bytes)
    names_off = localized_off + len(localized_bytes)
    for off in (languages_off, cell_off, entries_off, admin_off, localized_off, names_off):
        assert off % 4 == 0
    min_pop = int(level) if level.isdigit() else 0
    header = b"GLPL" + struct.pack("<HHIIIIIIIIIIIII", FORMAT_VERSION, 0, min_pop, date, n, len(used), len(localized_offsets),
                                   len(languages), languages_off, cell_off, entries_off, admin_off, localized_off,
                                   names_off, len(names)) + struct.pack("<I", 0)
    assert len(header) == HEADER_SIZE
    raw = (header + language_table + shared.cell_index + shared.entry_bytes + shared.admin_bytes + localized_bytes
           + names)

    # name blob bytes only referenced by localized records
    only_localized = sum(2 + len(t.encode("utf-8")) for t in blob.offsets)
    info = {
        "entries": n,
        "entriesDE": sum(1 for p in entries if p[4] == "DE"),
        "admin1": len(used),
        "localized": len(localized_offsets),
        "localizedShareBytes": len(localized_bytes) + only_localized,
    }
    return raw, info


def gzip_deterministic(raw: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=9, mtime=0) as g:
        g.write(raw)
    return buf.getvalue()


def deflate(data: bytes) -> int:
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return len(c.compress(data) + c.flush())


def kotlin_underscored(number: int) -> str:
    return f"{number:,}".replace(",", "_")


def pack_label(level: str, language: str | None) -> str:
    """The row of a file in the statistics: "15000" for the multilingual pack, else "1000-de"."""
    return level if language is None else f"{level}-{language}"


def kotlin_entry(
    number: int,
    language: str | None,
    file: str,
    sha: str,
    size: int,
    raw_size: int,
) -> str:
    """One line of the app's table (GeoPack in GeoPacks.kt); level = 0 stands for "all"."""
    lang = "" if language is None else f'language = "{language}", '
    return (f'GeoPack(level = {kotlin_underscored(number)}, {lang}file = "{file}", sha256 = "{sha}", '
            f'size = {kotlin_underscored(size)}L, rawSize = {kotlin_underscored(raw_size)}L),')


def stats_text(counts, stats) -> str:
    cols = ["entries", "entriesDE", "admin1", "localized", "localizedShareBytes", "rawSize", "gzSize", "xzSize",
            "apkDeflateOfRaw", "apkDeflateOfGz"]
    lines = ["class P: total %(p_total)d (DE %(p_total_de)d), population 0: %(p_pop0)d (DE %(p_pop0_de)d)" % counts,
             f"{'file':>12} " + " ".join(f"{c:>20}" for c in cols)]
    for label, row in stats["levels"].items():
        lines.append(f"{label:>12} " + " ".join(f"{row[c]:>20,}" for c in cols))
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Builds the offline place packs from GeoNames.")
    parser.add_argument("--work", default=os.path.join(os.path.expanduser("~"), ".cache", "glacier-geodata"))
    parser.add_argument("--out", help="output folder (default <work>/out)")
    parser.add_argument("--levels", default=DEFAULT_LEVELS,
                        help="comma separated: numbers, all, and the experimental all-plx")
    parser.add_argument("--stats", action="store_true", help="also print and write stats.json")
    parser.add_argument("--unihan-sha256", default=UNIHAN_SHA256, help=argparse.SUPPRESS)  # for the test
    parser.add_argument("--stats-file", help="with --stats: rewrite this text file after every level")
    args = parser.parse_args()
    levels: list[str] = []
    for x in args.levels.split(","):
        x = x.strip()
        if x:
            x = x if x in (ALL, ALL_WITH_PLX) else str(int(x))
            if x not in levels:
                levels.append(x)
    work = os.path.abspath(args.work)
    out = os.path.abspath(args.out or os.path.join(work, "out"))
    os.makedirs(out, exist_ok=True)
    started = time.time()

    paths = fetch_all(work, args.unihan_sha256)
    date = data_date(paths["allCountries.zip"])
    log(f"data date {date}")
    log("reading allCountries")
    places, counts, per_country, adm1_names = read_places(paths["allCountries.zip"], levels)
    # The admin1 name: the name of the region's own GeoNames entry (class A, code ADM1), because the UTF-8 column
    # of admin1CodesASCII.txt holds the ASCII spelling ("Baden-Wurttemberg") and a long form ("State of Berlin").
    # The table value is only the fallback if the entry is not in the dump.
    admin1_table_raw = read_admin1(paths["admin1CodesASCII.txt"])
    admin1_table = {k: (adm1_names.get(gid, name), gid) for k, (name, gid) in admin1_table_raw.items()}
    admin1_ids = {gid for _, gid in admin1_table.values()}
    log(f"{len(places)} candidate places")

    wanted = {p[0] for p in places}
    for p in places:
        if has_admin1(p, admin1_table):
            wanted.add(admin1_table[(p[4], p[5])][1])
    log("reading alternate names")
    simplified = read_simplified(paths[UNIHAN_FILE])
    log(f"{len(simplified)} Traditional characters mapped to Simplified")
    alternates = read_alternates(paths["alternateNamesV2.zip"], wanted, admin1_ids, simplified)
    del wanted
    log(f"{len(alternates)} localized names chosen")

    manifest_packs = []
    stats = {"dataDate": date, "classP": dict(counts), "classPPerCountry": dict(sorted(per_country.items())),
             "levels": {}}
    snippets = []
    for level in levels:
        shared = Level(level, places, admin1_table)
        experimental = level == ALL_WITH_PLX
        target = os.path.join(out, "experimental") if experimental else out
        os.makedirs(target, exist_ok=True)
        for languages in pack_languages(level):
            raw, info = build_pack(shared, alternates, date, languages)
            gz = gzip_deterministic(raw)
            name = pack_name(level, languages)
            with open(os.path.join(target, name), "wb") as f:
                f.write(gz)
            sha = hashlib.sha256(gz).hexdigest()
            language = None if len(languages) > 1 else languages[0]
            if not experimental:
                number = 0 if level == ALL else int(level)
                manifest_packs.append({"level": level if level == ALL else number, "language": language,
                                       "file": name, "entries": info["entries"], "rawSize": len(raw),
                                       "gzSize": len(gz), "sha256": sha})
                snippets.append(kotlin_entry(number, language, name, sha, len(gz), len(raw)))
            log(f"{name}: {info['entries']} entries, raw {len(raw)}, gz {len(gz)}")
            if args.stats:
                stats["levels"][pack_label(level, language)] = {
                    **info,
                    "rawSize": len(raw),
                    "gzSize": len(gz),
                    "xzSize": len(lzma.compress(raw, format=lzma.FORMAT_XZ, preset=9 | lzma.PRESET_EXTREME)),
                    "apkDeflateOfRaw": deflate(raw),
                    "apkDeflateOfGz": deflate(gz),
                }
                if args.stats_file:
                    with open(args.stats_file, "w", encoding="utf-8", newline="\n") as f:
                        f.write(stats_text(counts, stats) + "\n")
            del raw, gz
        del shared

    manifest = {"formatVersion": MANIFEST_VERSION, "dataDate": f"{date // 10000:04d}-{date // 100 % 100:02d}-{date % 100:02d}",
                "packs": manifest_packs}
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")

    if args.stats:
        with open(os.path.join(out, "stats.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(stats, f, indent=2)
            f.write("\n")
        print(stats_text(counts, stats))

    print()
    for line in snippets:
        print(line)
    log(f"done in {time.time() - started:.0f} s")


if __name__ == "__main__":
    main()
