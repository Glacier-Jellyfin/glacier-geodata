# Setting up the repository

One-time checklist for the owner. It mirrors the hardening of the app
repository. Delete this file once everything is done.

## Create and fill

- [ ] Create `Glacier-Jellyfin/glacier-geodata` (public, empty, no README,
      no licence, no .gitignore). Description: "Offline place name data for
      Glacier, built from GeoNames". Topics: `geonames`, `android-tv`.
- [ ] Turn off Wiki, Projects and Discussions. Keep Issues if wanted.
- [ ] Push the content of this folder as the first commit on `main`
      (`chore: initial import`). Do it before the rules below, or temporarily
      allow the push as an admin.
- [ ] Settings › General › Pull Requests: allow squash merging only, default
      message "Pull request title". Turn on "Automatically delete head
      branches" and "Allow auto-merge".

## Actions

- [ ] Settings › Actions › General › Actions permissions: "Allow
      Glacier-Jellyfin actions and reusable workflows, and select
      non-Glacier-Jellyfin actions", with these allowed (all pinned by SHA):
      `actions/checkout`, `actions/attest-build-provenance`,
      `zizmorcore/zizmor-action`, `amannn/action-semantic-pull-request`.
      Dependabot updates add nothing new, so the list stays short.
- [ ] Turn on "Require actions to be pinned to a full-length commit SHA".
- [ ] Workflow permissions: "Read repository contents and packages
      permissions". Leave "Allow GitHub Actions to create and approve pull
      requests" off.
- [ ] Fork pull requests: "Require approval for all external contributors".

## Environment

- [ ] Settings › Environments › New environment `geodata`.
- [ ] Required reviewers: `Jeansy91`. Turn off "Allow administrators to
      bypass configured protection rules" if the app's `stores` environment
      does the same.
- [ ] Deployment branches and tags: "Selected branches and tags", add the
      branch rule `main` only.
- [ ] No secrets are needed. The workflow uses only `GITHUB_TOKEN`.

## Rulesets

- [ ] Settings › Rules › Rulesets › New branch ruleset "main", enforcement
      Active, target the default branch. Rules:
  - [ ] Restrict deletions and block force pushes
  - [ ] Require a linear history
  - [ ] Require a pull request before merging (squash only, 0 or 1 approvals
        as in the app repository, dismiss stale approvals)
  - [ ] Require status checks: `script`, `zizmor` (from `CI`) and
        `conventional-title` (from `PR title`). Run the CI once first, so the
        checks can be selected.
  - [ ] Require signed commits only if the app repository does
- [ ] Bypass list: repository admin only, "for pull requests only" if offered.
- [ ] New tag ruleset "geodata tags": target tags `geodata-*`, restrict
      updates and deletions, so a published tag never moves. Creation stays
      possible for the workflow (it creates the tag with the release).

## Releases

- [ ] Settings › General › Releases: turn on "Enable release immutability".
      From then on a published release and its tag cannot change. The
      workflow uploads the assets while it creates the release. If the first
      run fails on an upload, check that `gh release create` published the
      release only after all assets were there, and adjust the step if not. A wrong release is replaced by a new tag (`geodata-YYYY-MM.1`),
      not edited.

## Security

- [ ] Settings › Code security: turn on Dependency graph, Dependabot alerts,
      Dependabot security updates, Secret scanning and Push protection.
- [ ] Private vulnerability reporting: turn on if wanted. `SECURITY.md`
      points to the app repository, so keep that consistent.
- [ ] Code scanning: the `zizmor` job of `ci.yml` uploads its findings. No
      CodeQL setup is needed for the one Python script. Add the `actions` and
      `python` languages of CodeQL later if wanted.
- [ ] OpenSSF Scorecard (optional): copy `.github/workflows/scorecard.yml`
      from the app repository, which adds the Branch-Protection and
      Code-Review checks. Add `ossf/scorecard-action` and
      `github/codeql-action/upload-sarif` to the Actions allowlist then.

## First release and switch of the app

- [ ] Actions › Geodata › Run workflow on `main`, tag empty, approve in the
      environment. Check the release: not Latest, 29 packs and
      `manifest.json`, release notes show the table.
- [ ] In the app repository run
      `python3 -I scripts/geodata/pin-release.py <tag>`, run the unit tests of
      `core:data` and commit `GeoPacks.kt` and `places-15000.pack`.
- [ ] After that app version is released, the old release `geodata-2026-11` of
      the app repository is no longer needed for new installs. Delete it only
      when no published app version still uses its URL (older versions
      download from it). The safe choice is to keep it.
