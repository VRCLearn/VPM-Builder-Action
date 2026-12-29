# Local verification

Use Python 3.11 or later. The package builder uses the Python standard library. For site builds, install Node.js 24 with npm. Run the examples from a checkout of this repository. The commands create fresh output directories and refuse to replace existing releases or sites.

## Package preview

The unmodified [package template](https://github.com/VRCLearn/Template-VPM-Package) builds Package Maker itself. To preview your own package, use **Tools → VRCLearn → Package Maker** in a template copy and select **Initialize repository**. This sets the Git inclusion rule, the release workflow target and the catalog configuration. See the [package guide](https://github.com/VRCLearn/VPM-Template-Docs/blob/main/en-US/package.md) for asset conversion and manual setup.

Run the following command from the builder checkout. Replace the sample path and repository with yours.

```sh
python -B tools/build_package.py --root ../MyTool --package Packages/com.alice.mytool --repository Alice/MyTool --check-listing --output dist/release
```

Without `--package`, the builder requires one package under `Packages/`. In a Git checkout, ignored, untracked dependencies are excluded from automatic selection. If you configure the template manually, update `Packages/.gitignore` and the workflow’s `package` input when renaming your package. Pass `--tag 1.0.0` to require the version that would be published. The package template uses `--check-listing` to check the ZIP against the site’s indexing rules. Omit it for standalone packaging. Inspect the four files in `dist/release`. Nothing is uploaded.

Open `README.md` in the ZIP to check the release links. Both archives use the package version as the GitHub tag. Relative links to files and directories open the tagged source, and images load from the same tag on `raw.githubusercontent.com`. Paths resolve from the original README location. Links within the page and absolute URLs stay unchanged. Preview links will work online once the tag exists.

## Test a prerelease

Use the same bare version in the package manifest, dated changelog heading and Git tag. For example, pass `--tag 1.2.0-beta.1` to the local build above. Prerelease identifiers follow SemVer. Omit the `v` prefix and build metadata such as `+build.5`.

Caller workflows must listen for both kinds of tag under `on.push`.

```yaml
tags: ['[0-9]+.[0-9]+.[0-9]+', '[0-9]+.[0-9]+.[0-9]+-*']
```

The publisher checks the manifest, tag and changelog for both generated and supplied artifacts. A tag such as `1.2.0-rc.1` creates a GitHub prerelease and leaves Latest unchanged. A new `1.2.0` tag publishes a separate stable release. Set `stableOnly` to `true` in `source.json` to exclude prereleases from the VPM index. By default the index includes both and the website prefers a stable release when available.

## Catalog from published packages

```sh
npm ci --ignore-scripts
python -B tools/build_listing.py --project ../Template-VPM-Listing --output dist/catalog
python -m http.server 8000 --bind 127.0.0.1 --directory dist/catalog
```

Open [the local site](http://127.0.0.1:8000/). The catalog links still point to the configured public URLs. GitHub requests can use `GITHUB_TOKEN` to raise the API rate limit. ZIP requests never receive that token.

Use `--project` for either template. With no root `source.json`, the command reports a skip, exits successfully and leaves the output untouched. Invalid configuration causes an error. To preview the package template after publishing, replace `../Template-VPM-Listing` above with your package repository path.

## Offline demo and regression tests

After installing the locked dependencies, the demo runs without GitHub, Unity or a VPM installation. It generates synthetic Avatar, World and general-purpose packages for layout tests. The example.org URLs are placeholders for offline testing. Google Chrome is required for the browser checks.

```sh
npm ci --ignore-scripts
npm ci --prefix tests --ignore-scripts
python -B -X utf8 -m unittest discover -s tests -v
python -B tools/build_demo_release.py build --output dist/releases
mv dist/releases/org.example.layout.general-*.unitypackage dist/
cp -R examples/website dist/website
python -B tools/build_demo_release.py config --output dist/source.json --base-url http://127.0.0.1:8000/
python -B tools/build_listing.py --project dist --local-release dist/releases --output dist/site
mv dist/releases dist/site/
python -m http.server 8000 --bind 127.0.0.1 --directory dist/site
```

In another terminal run `node tests/check-layout.js`. The checks cover five languages, fourteen viewport widths, preferences, keyboard navigation, search, both copy buttons, individual sources and downloads.

The demo files are development fixtures. The public templates do not need any of these scripts or dependencies in their own repositories.
