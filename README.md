# Glacier geodata

The offline place name data of [Glacier](https://github.com/Glacier-Jellyfin/glacier-androidtv),
a Jellyfin client for Android TV. The photo viewer of the app uses it to show
the place of a photo from its GPS coordinates, without a network connection
and without sending the coordinates anywhere.

This repository holds the build script and the workflow that publishes the
data as releases. It does not hold the data itself. The app is in
[Glacier-Jellyfin/glacier-androidtv](https://github.com/Glacier-Jellyfin/glacier-androidtv).

## Data source

The data is a subset of [GeoNames](https://www.geonames.org), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The packs hold
populated places (feature class P) with the name of the region and the names
of place and region in English, German, Spanish, French, Italian, Dutch,
Portuguese, Polish, Hungarian, Romanian and Simplified Chinese. They are converted to Glacier's binary format. The released files
are therefore also under CC BY 4.0, attributed to GeoNames. The script and the
workflows are under GPL-3.0-or-later (see `REUSE.toml` and `LICENSES/`).

## Chinese names

Chinese names use the Simplified tags of GeoNames first. Plain `zh` names mix
both scripts, so they are converted to Simplified with `kSimplifiedVariant` of
the Unicode Unihan database. The build downloads `Unihan.zip` of a fixed Unicode
version and checks its SHA-256. The details are in `docs/FORMAT.md`.

## Format

The binary format and the files of a release are specified in
[docs/FORMAT.md](docs/FORMAT.md).

## Releases

A release is named `geodata-YYYY-MM` (or `geodata-YYYY-MM.N` for a second one
in the same month) and holds 45 packs and `manifest.json`. It is never marked
as Latest and never a pre-release. It holds data, not an app version.

To make one:

1. Open Actions › Geodata › Run workflow on `main`. Leave the tag empty for
   the current month, or give a tag such as `geodata-2026-11.1`.
2. Approve the run in the environment `geodata`.
3. The job downloads GeoNames, runs `scripts/build-places.py`, checks that the
   folder holds exactly the expected files and that the manifest matches
   them, attests every file (build provenance) and creates the release.

GeoNames changes daily, so a local build never equals a release. Never pin a
local build.

## Pinning in the app

The app pins a release by checksum. Run the script of the app repository
next to its sources:

```sh
python3 -I scripts/geodata/pin-release.py geodata-2026-11
```

It verifies the attestation of `manifest.json` and `places-15000.bin.gz`
(`gh attestation verify`, signer workflow
`Glacier-Jellyfin/glacier-geodata/.github/workflows/geodata.yml`), checks the
manifest, then rewrites `GeoPacks.kt` and the bundled pack of the app. See
`docs/RELEASING.md` in the app repository.

To check a downloaded file by hand:

```sh
gh attestation verify places-15000.bin.gz \
  --repo Glacier-Jellyfin/glacier-geodata \
  --signer-workflow Glacier-Jellyfin/glacier-geodata/.github/workflows/geodata.yml
```

## Local build

For development only. The first run downloads about 600 MB (GeoNames and Unicode Unihan) into
the cache folder. The `all` level needs a few GB of memory.

```sh
python3 -I scripts/build-places.py --work ~/.cache/glacier-geodata --out build/geodata
```

`--levels` limits the run to some levels. Python 3 and its standard library
are enough. The test builds a tiny synthetic dump and needs no download:

```sh
python3 -I scripts/test_build.py
```

## Contributing

Pull requests are squash-merged, so the title must follow
[Conventional Commits](https://www.conventionalcommits.org). Keep text and
code comments in English, in short sentences. Security reports: see
[SECURITY.md](SECURITY.md).

## Attribution

Contains data of [GeoNames](https://www.geonames.org), CC BY 4.0. Chinese names
are converted with Unicode Unihan data, Copyright (c) Unicode, Inc., under the
[Unicode License v3](https://www.unicode.org/license.txt).
