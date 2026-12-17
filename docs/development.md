# Local verification

Use Python 3.11 or later. The package builder uses the Python standard library. For site builds, install Node.js 24 with npm. Run the examples from a checkout of this repository. The commands create fresh output directories and refuse to replace existing releases or sites.

## Package preview

```sh
python -B tools/build_package.py --root ../Template-VPM-Package --repository Alice/MyTool --check-listing --output dist/release
```

Use `--package Packages/com.alice.mytool` to specify a package. Pass `--tag 1.0.0` to require the version that would be published. The package template uses `--check-listing` to check the ZIP against the site’s indexing rules. Omit it for standalone packaging. Inspect the four files in `dist/release`. Nothing is uploaded.

## Catalog from published packages

```sh
npm ci --ignore-scripts
python -B tools/build_listing.py --project ../Template-VPM-Listing --output dist/catalog
python -m http.server 8000 --bind 127.0.0.1 --directory dist/catalog
```

Open [the local site](http://127.0.0.1:8000/). The catalog links still point to the configured public URLs. GitHub requests can use `GITHUB_TOKEN` to raise the API rate limit. ZIP requests never receive that token.

Use `--project` for either repository. The builder looks for `source.json` directly in that directory. When the file is absent, supply the repository and Pages URL so the builder can use the embedded manifest and published ZIPs. With `Alice/MyTool` checked out beside this repository, run the following command.

```sh
python -B tools/build_listing.py --project ../MyTool --repository Alice/MyTool --base-url https://alice.github.io/MyTool/ --output dist/package-site
```

## Offline demo and regression tests

After installing the locked dependencies, the demo runs without GitHub, Unity or a VPM installation. It reproduces the three example packages hosted in the listing template's original release. Google Chrome is required for the browser checks.

```sh
npm ci --ignore-scripts
npm ci --prefix tests --ignore-scripts
python -B -X utf8 -m unittest discover -s tests -v
python -B tools/build_demo_release.py build --output dist/releases
cp -R examples/website dist/website
python -B tools/build_demo_release.py config --output dist/source.json --base-url http://127.0.0.1:8000/
python -B tools/build_listing.py --project dist --local-release dist/releases --output dist/site
mv dist/releases dist/site/
python -m http.server 8000 --bind 127.0.0.1 --directory dist/site
```

In another terminal run `node tests/check-layout.js`. The checks cover five languages, fourteen viewport widths, preferences, keyboard navigation, search, both copy buttons, individual sources and downloads.

The demo files are development fixtures. The public templates do not need any of these scripts or dependencies in their own repositories.
