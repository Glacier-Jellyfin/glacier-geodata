# Place pack format

This is the single specification of the binary format of the place packs
(`places-*.bin.gz`) that `scripts/build-places.py` writes and the Glacier app
reads. The reader is `PlacePack` in the app repository
([glacier-androidtv](https://github.com/Glacier-Jellyfin/glacier-androidtv)).
Change this file, the script and the reader together, and raise the version
for any change that old readers cannot handle.

A pack file is gzipped (deterministic: the same input gives the same bytes).
The text below describes the unpacked bytes. The app also reads format v1
(key shift 2, three languages) and v2 (key shift 3, at most 8 languages). Nothing here is written as v1 or v2 any more.
v3 differs from v2 only in the language bits of the key (4 instead of 3, so up to 16 languages),
the version number and the limit of entryCount + admin1Count.

## Files of a release

- `places-15000.bin.gz` holds all eleven languages. It is shipped in the app
  and never downloaded.
- `places-<level>-<language>.bin.gz` for the levels 5000, 1000, 500 and
  `all`, and the languages `en`, `de`, `es`, `fr`, `it`, `nl`, `pt`, `pl`, `hu`,
  `ro` and `zh` (44 files, 45 packs with the bundled one). Each is a normal v3 pack whose language table holds just that
  one language (languageCount 1, language index 0). The place lists of all
  packs of a level are identical, only the names differ.
- `manifest.json` (formatVersion 3): `dataDate` (yyyy-mm-dd) and `packs`, one
  entry per file in the order above, with `level` (number, or `"all"`),
  `language` (null for the multilingual pack), `file`, `entries`, `rawSize`,
  `gzSize` and `sha256` (of the gzipped file).

## Binary format v3

All integers are little-endian.

```text
Every section starts at a 4-byte aligned offset (zero padding).

Header, 64 bytes at offset 0:
    0  4 bytes  magic "GLPL"
    4  u16      version = 3 (the app also reads v1: key shift 2, three languages, and v2: key shift 3)
    6  u16      flags = 0
    8  u32      minPopulation (the level, 0 for "all")
    12 u32      dataDate as yyyymmdd (Last-Modified of allCountries.zip, else build date UTC)
    16 u32      entryCount
    20 u32      admin1Count
    24 u32      localizedCount
    28 u32      languageCount (11 in the pack of level 15000, 1 in every other pack)
    32 u32      languagesOffset
    36 u32      cellIndexOffset
    40 u32      entriesOffset
    44 u32      admin1Offset
    48 u32      localizedOffset
    52 u32      namesOffset
    56 u32      namesSize in bytes
    60 u32      reserved = 0
Languages: languageCount x 4 bytes, 2 ASCII bytes ISO 639-1 ("en", "de", "es", "fr", "it", "nl", "pt", "pl", "hu", "ro", "zh"
    in this order for level 15000. New languages are only appended, so an index never changes, only the one language of the file otherwise) + 2 zero bytes. The index in
    this table is the language index below.
Cell index: (180 * 360 + 1) x u32. Grid of 1x1 degree cells,
    cell(lat, lon) = (floor(lat) + 90) * 360 + (floor(lon) + 180), lat clamped to
    [-90, 89.99999], lon normalised to [-180, 180) (180 -> -180). cellIndex[c] is the index
    of the first entry of cell c, cellIndex[64800] = entryCount.
Entries: entryCount x 16 bytes, sorted by (cell, lat, lon, geonameid):
    0 i32 latitude in 1e-5 degrees (rounded half away from zero), 4 i32 longitude likewise,
    8 2 bytes ISO 3166-1 alpha-2 country code (zero bytes if missing), 10 u16 admin1 index
    (0xFFFF = none), 12 u32 offset of the name in the name blob.
    The cell of an entry is taken from its stored (rounded) coordinates.
Admin1 table: admin1Count x 8 bytes, sorted by (country, admin1 code), only regions that an
    entry references: 0 2 bytes country code, 2 u16 reserved 0, 4 u32 name offset (the
    name of the region's own GeoNames entry (class A, code ADM1, the geonameid of
    admin1CodesASCII.txt), because the name columns of that file are ASCII ("Baden-Wurttemberg")
    or a long form ("State of Berlin"); column 2 only if the entry is not in the dump).
Localized names: localizedCount x 8 bytes sorted by key: u32 key = (target << 4) | language
    index, where target is the entry index for places and entryCount + admin1 index for
    regions; u32 name offset. A record exists only where the name differs from the stored
    GeoNames name. Names of places: the first preferred name, else the first plain name; names
    of regions: only a preferred name (isPreferredName=1, not historic or colloquial).
    Language "pt" serves pt-PT and pt-BR alike (GeoNames "pt" rows only).
    Language "zh" is Simplified Chinese. A name with a Simplified tag (zh-Hans, zh-CN, zh-SG, zh-MY)
    wins over a plain "zh" name (the first preferred, else the first plain name, within each group).
    The Traditional tags (zh-Hant, zh-TW, zh-HK, zh-MO) are never used. Plain "zh" mixes both scripts,
    so the chosen plain "zh" name (not a name of a Simplified tag) is converted to Simplified character by
    character with kSimplifiedVariant of Unicode Unihan (Unihan_Variants.txt of a fixed Unicode version): a
    character is mapped if it has exactly one variant that is not itself, plus a few overrides of the
    script. If the result equals the stored name, there is no record.
    Language "ro": the GeoNames cedilla letters (s and t with cedilla) are written as the comma-below
    letters (s and t with comma below), which is the correct Romanian spelling.
Name blob: namesSize bytes of strings, each u16 byte length + UTF-8 bytes, deduplicated;
    offsets point at the length prefix.

Limits: entryCount + admin1Count must stay below 2^28 (key, 4 bits language), admin1Count below 65535, the
name blob below 4 GiB; the script checks all three.

Lookup: nearest entry by haversine (radius 6371.0088 km) over the cell of the query and its
neighbours, widening ring by ring until the ring's minimum distance exceeds the best found
or 50 km; nothing is found beyond 50 km. Longitude wraps at the antimeridian, near the
poles the needed number of columns follows from the latitude (all columns above 89 degrees).
Ties go to the lower entry index.
```
