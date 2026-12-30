# vdailyapp/actions

Reusable GitHub Actions workflows, so every repository builds, versions and publishes the same way.

| Workflow | What it does |
| --- | --- |
| [`docker-build.yml`](.github/workflows/docker-build.yml) | Builds a multi-arch image on native amd64 and arm64 runners and pushes it to GHCR or another registry |
| [`release.yml`](.github/workflows/release.yml) | Raises the version, commits, tags `vX.Y.Z` and creates a GitHub release |
| [`publish-package.yml`](.github/workflows/publish-package.yml) | Publishes a package to npm, crates.io or PyPI |

Use the `@v1` tag. It follows the latest compatible release. All inputs are described at the top of each workflow file.

## Build a Docker image

```yaml
# .github/workflows/docker.yml
name: Docker
on:
  push:
    branches: [main, develop]
    tags: ["v*.*.*"]
  pull_request:

permissions:
  contents: read
  packages: write

jobs:
  image:
    uses: vdailyapp/actions/.github/workflows/docker-build.yml@v1
```

The image is `ghcr.io/<owner>/<repo>`. Pull requests build without pushing.

| Tag | When |
| --- | --- |
| `sha-<7 characters>` | every push |
| `<branch>` | push to a branch |
| `latest` | default branch |
| `dev` | `develop` branch |
| `1.2.3`, `1.2` | tag `v1.2.3`, or the `version` input |

For several images in one repository, call the workflow once per image with `image`, `context` and `target`:

```yaml
jobs:
  images:
    strategy:
      matrix:
        include:
          - { name: api, context: . }
          - { name: web, context: apps/web }
    uses: vdailyapp/actions/.github/workflows/docker-build.yml@v1
    with:
      image: ${{ github.repository }}/${{ matrix.name }}
      context: ${{ matrix.context }}
```

For Docker Hub, set `registry: docker.io` and `image`, and pass the `registry-username` and `registry-password` secrets.

## Release a version, then publish it

```yaml
# .github/workflows/release.yml
name: Release
on:
  workflow_dispatch:
    inputs:
      bump:
        type: choice
        options: [auto, patch, minor, major]
        default: auto

permissions:
  contents: read

jobs:
  release:
    uses: vdailyapp/actions/.github/workflows/release.yml@v1
    permissions:
      contents: write
    with:
      bump: ${{ inputs.bump }}

  image:
    needs: release
    uses: vdailyapp/actions/.github/workflows/docker-build.yml@v1
    permissions:
      contents: read
      packages: write
    with:
      ref: ${{ needs.release.outputs.tag }}
      version: ${{ needs.release.outputs.version }}

  package: # only for repositories that publish a package
    needs: release
    uses: vdailyapp/actions/.github/workflows/publish-package.yml@v1
    permissions:
      contents: read
      packages: write
    with:
      ecosystem: npm # or cargo, pypi
      ref: ${{ needs.release.outputs.tag }}
      build-command: npm ci && npm run build
    secrets:
      token: ${{ secrets.NPM_TOKEN }}
```

Chain the jobs with `needs` as above. A tag pushed with `GITHUB_TOKEN` does not start other workflows.

How `auto` picks the version from [Conventional Commits](https://www.conventionalcommits.org) since the last tag:

| Commits | Change |
| --- | --- |
| `feat!:` or `BREAKING CHANGE:` | major (minor before 1.0.0) |
| `feat:` | minor |
| anything else | patch |

The first release keeps the version that the project already declares. The workflow updates `Cargo.toml`, `package.json` and `pyproject.toml` at the root, with `Cargo.lock`, `package-lock.json` and `uv.lock`. Use `version-files` for other paths, or `none` to release from tags only.

The release commit goes straight to the branch, so branch protection must let GitHub Actions push.

## Work on this repository

`python3 tests/test_release.py` tests the version logic. CI also runs actionlint, builds a small image and packs a fixture for each package registry without uploading anything.

To release, run **Release this repository** from the Actions tab. It creates the `vX.Y.Z` tag and moves `vX`.
