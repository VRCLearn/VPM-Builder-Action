# Workflow reference

The site workflow files in [Template-VPM-Listing](https://github.com/VRCLearn/Template-VPM-Listing/tree/main/.github/workflows) and [Template-VPM-Package](https://github.com/VRCLearn/Template-VPM-Package/tree/main/.github/workflows) are ready to copy. Use a job-level `uses` reference on GitHub.com. The builder reads its own [workflow repository and SHA](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#job-context) so the workflow and its supporting code come from the same commit, including calls to a branch.

## build-listing.yml

Builds only from the caller's default branch. Enable GitHub Pages in Actions mode. The reusable build receives only `contents: read` and returns `ready`, `artifact_name` and `artifact_id`. The template’s local deployment job holds `actions: read`, `pages: write` and `id-token: write`. It verifies the artifact name and ID within the current run before deploying, including on retries.

Both templates use the root [source.json](listing.md) for catalog metadata and package sources. If the file is absent, the workflow skips site setup, building, upload and deployment. When all configured GitHub sources are awaiting their first public release, the workflow checks the site settings and skips deployment. An existing site stays online. An invalid configuration fails the build.

| Input | Default | Purpose |
| --- | --- | --- |
| `index-script` | Built-in Python builder | Optional repository-relative Python script for a custom catalog. It runs in the caller's working directory with `--output PATH` and a read-only GitHub token. Only use trusted code. |
| `config-flag` | Omitted | Optional flag such as `--config` to pass the source path to the custom script. |
| `indent` | `4` | Indentation of the custom script's JSON index after localization. |

Both templates refresh on release events and pushes that change `source.json`, `website/` or the site workflow. The daily build compares the generated site with the published `site.sha256` and skips deployment when unchanged. Manual runs always redeploy a ready site. Set the repository variable `VPM_SCHEDULED_REFRESH` to `false` to disable scheduled builds. The package template dispatches a refresh after it publishes a release. If you publish via another workflow, dispatch the listing from the default branch using a job with `actions: write`. See [GitHub's event rules](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow).

## release-package.yml

Manual dispatch builds and verifies a downloadable artifact. Only a push creating a new bare stable version tag can publish. The release job needs `contents: write`. For a website in the same repository, also grant `actions: write` to dispatch the Pages workflow after publication. The build itself runs with read-only contents access.

| Input | Default | Purpose |
| --- | --- | --- |
| `artifact-name` | Omitted | Validate an existing artifact from this run and skip building. Omit `package`, `unity-root` and `root-guid` when using this input. |
| `package` | Auto-detect | Path such as `Packages/com.alice.mytool`. Prefer an embedded package. Explicitly use `.` for a root package and write output outside the checkout. Keep unrelated files out of the package root. The builder excludes site configuration, website assets and Unity project directories. |
| `unity-root` | `Assets/<author.name>/<displayName>` | Manual UnityPackage destination, for example `Assets/Alice/Tool`. |
| `root-guid` | Generated | Unity folder GUID for the manual import destination. |
| `refresh-listing` | `false` | Check the ZIP against the site’s indexing rules when the tagged checkout includes `source.json`, then dispatch the caller’s `build-listing.yml` from the default branch after the verified release. |

### Publish a custom build

Upload the finished files as one artifact in an earlier job of the same workflow run. For example, use `actions/upload-artifact` with `name: custom-release` and `path: release-assets/` in a job called `build`. Then add this job, replacing the placeholder with a reviewed commit SHA.

```yaml
    release:
        needs: build
        permissions:
            contents: write
        uses: VRCLearn/VPM-Builder-Action/.github/workflows/release-package.yml@<full-commit-sha>
        with:
            artifact-name: custom-release
```

Put exactly four files at the artifact root. Set `name` and `version` from the manifest and generate the fourth file from that directory with the following command.

```sh
sha256sum "$name-$version.zip" "$name-$version.unitypackage" package.json > SHA256SUMS.txt
```

- The ZIP must contain a byte-identical `package.json` and a `CHANGELOG.md` entry for the stable version at its root. Set the manifest URL to `https://github.com/OWNER/REPO/releases/download/VERSION/NAME-VERSION.zip`. If present, `sourceRevision` must match the checked-out commit.
- The UnityPackage must use the `archtemp.tar` gzip filename and contain GUID records with `pathname` and `asset.meta`. The custom build is responsible for the imported content.
- Manual dispatch only validates the artifact. On creation of a matching stable tag, the publish job downloads the files again and checks them against the digest from validation before contacting GitHub Releases.

## Updating

The templates follow `VRCLearn/VPM-Builder-Action` on `main` for website builds. The next build picks up changes to the shared code. This trusts the builder to generate the content published by your site. To freeze the website builder, replace `@main` in the template’s `build-listing.yml` with a reviewed full commit SHA. Changes to the template’s own workflow file require a manual update.

Keep `release-package.yml` pinned to a reviewed 40-character commit SHA. Review [builder changes](https://github.com/VRCLearn/VPM-Builder-Action/commits/main/) and test a manual package build when changing that pin. Website updates leave the package build and publication code unchanged.

GitHub may disable [scheduled workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) after 60 days of inactivity in a public repository. Re-enable the workflow in Actions to resume daily checks.
