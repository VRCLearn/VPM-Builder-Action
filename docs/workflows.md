# Workflow reference

The caller files in [Template-VPM-Listing](https://github.com/VRCLearn/Template-VPM-Listing/tree/main/.github/workflows) and [Template-VPM-Package](https://github.com/VRCLearn/Template-VPM-Package/tree/main/.github/workflows) are ready to copy. Use a job-level `uses` reference on GitHub.com. The builder reads its own [workflow repository and SHA](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#job-context) so each call has one pin for the workflow and all supporting code.

## build-listing.yml

Builds only from the caller's default branch. Enable GitHub Pages in Actions mode. The caller grants `contents: read`, `actions: read`, `pages: write` and `id-token: write`. The deployment job waits for the exact artifact ID and name produced by the build, including on retries.

| Input | Default | Purpose |
| --- | --- | --- |
| `source` | Root `source.json` for a catalog, omitted for a single package | Caller-relative configuration file. See the [listing guide](listing.md). |
| `single-package` | `false` | Use the caller's own releases, embedded manifest and Pages address. |
| `package` | Auto-detect | Path to the embedded package in single-package mode. |
| `index-script` | Built-in Python builder | Optional repository-relative Python script for a custom catalog. It runs in the caller's working directory with `--output PATH` and a read-only GitHub token. Only use trusted code. |
| `config-flag` | Omitted | Optional flag such as `--config` to pass the source path to the custom script. |
| `indent` | `4` | Indentation of the custom script's JSON index after localization. |

The package template refreshes its site after publication. The listing template can aggregate multiple GitHub repositories and HTTPS archives. If you publish via another workflow, dispatch the listing from the default branch using a job with `actions: write`. See [GitHub's event rules](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow).

## release-package.yml

Manual dispatch builds and verifies a downloadable artifact. Only a push creating a new bare stable version tag can publish. The release job needs `contents: write`. For a website in the same repository, also grant `actions: write` to dispatch the Pages workflow after publication. The build itself runs with read-only contents access.

| Input | Default | Purpose |
| --- | --- | --- |
| `package` | Auto-detect | Path such as `Packages/com.alice.mytool`. Use a directory below the repository root. |
| `refresh-listing` | `false` | Check the ZIP against the site’s indexing rules before publishing, then dispatch the caller’s `build-listing.yml` from the default branch after the verified release. |

## Updating

Review the changes in [VPM-Builder-Action](https://github.com/VRCLearn/VPM-Builder-Action/commits/main/) and copy the full 40-character commit ID. In your caller files, replace the SHA after `.yml@` on each `VRCLearn/VPM-Builder-Action` line. Keep the package and listing workflows pinned to the same revision. Preview the package before publishing your next version.

Use a public builder revision reachable from the caller. The workflow identity fields used by these workflows are available on GitHub.com. Some offline linters do not yet recognize them.
