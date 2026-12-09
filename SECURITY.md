# Security policy

This repository builds the place name data of Glacier. Security reports for
the data, the build script or the workflows follow the policy of the app
repository: [SECURITY.md](https://github.com/Glacier-Jellyfin/glacier-androidtv/blob/main/SECURITY.md).

Please do not open a public issue. Report privately through the app
repository: https://github.com/Glacier-Jellyfin/glacier-androidtv/security/advisories/new

## Verifying a release

Every file of a release carries a signed build provenance attestation made by
the `Geodata` workflow of this repository. With the GitHub CLI:

```sh
gh attestation verify places-15000.bin.gz \
  --repo Glacier-Jellyfin/glacier-geodata \
  --signer-workflow Glacier-Jellyfin/glacier-geodata/.github/workflows/geodata.yml \
  --source-ref refs/heads/main
```
