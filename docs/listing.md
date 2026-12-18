# Publish a VPM catalog

[Template-VPM-Listing](https://github.com/VRCLearn/Template-VPM-Listing) can list packages that already have public releases. Their repositories and release processes stay unchanged. For a new package with its own website, see the [package guide](package.md).

## 1. Create the catalog

Select **Use this template → Create a new repository**. This example uses `Alice/Catalog` for the new site and `Alice/MyTool` for an existing repository with a VPM ZIP attached to a public GitHub Release.

Open **Settings → Pages** in the new repository. Under **Build and deployment → Source**, select **GitHub Actions**. The template includes the workflow.

## 2. Edit source.json

Removing the root `source.json` skips future builds and leaves the published site untouched. An empty or invalid file causes a build error.

Replace the example in the root of your catalog with your details. Remove unused VRCLearn artwork and translations, or replace them with your own.

```json
{
    "name": "Alice's Tools",
    "id": "com.alice.catalog",
    "author": { "name": "Alice" },
    "url": "https://alice.github.io/Catalog/index.json",
    "githubRepos": ["Alice/MyTool"]
}
```

- Give the listing a unique, stable ID, separate from package IDs.
- Use the full public HTTPS address of your catalog's `index.json`. Preserve the repository name's capitalization.
- Use GitHub owner/repository pairs for `githubRepos`. To include a second repository, add it to the array, for example `["Alice/MyTool", "Bob/AnotherTool"]`.
- A release can include a standalone `package.json` with a `url` pointing to its ZIP in that release. With a GitHub SHA-256 digest, the builder only downloads the manifest. Missing digest? It checks the ZIP and computes its hash. An invalid attached manifest fails the build.
- Other ZIPs are read directly. Drafts and unrelated GitHub ZIPs without a root manifest are skipped. Package versions come from manifests, independent of Git tag names.
- To limit a GitHub source to specific IDs, use `"githubRepos": [{"repo": "Alice/MyTool", "packages": ["com.alice.mytool"]}]`. To exclude prerelease versions across all sources and GitHub releases marked as prereleases, set `"stableOnly": true` at the top level. The default includes prereleases.

For packages hosted elsewhere, include a `packages` array alongside or instead of `githubRepos`. The following fragment goes inside the same configuration.

```json
{
    "packages": [
        {
            "name": "com.alice.mytool",
            "releases": ["https://downloads.example.org/MyTool-1.0.0.zip"]
        }
    ]
}
```

Each direct archive must match the configured package name. The builder checks GitHub asset sizes and digests when provided, rejects conflicting downloads for a version, and requires a valid semantic version. The limits are 64 MiB per ZIP and 1 MiB per package manifest. When all configured repositories have no public releases yet, the workflow skips deployment and leaves any live site untouched. If releases exist but none contain a usable package, the build fails.

### Select packages from another VPM catalog

Add `vpmRepos` to `source.json` to include a dependency such as NDMF alongside your own releases. You can also use it alone or with direct ZIPs.

```json
{
    "githubRepos": ["Alice/MyTool"],
    "vpmRepos": [
        {
            "url": "https://vpm.nadena.dev/vpm.json",
            "packages": ["nadena.dev.ndmf"]
        }
    ]
}
```

Use a public HTTPS index URL and a nonempty list of exact package IDs. Each build reads the current index (up to 16 MiB) and copies every selected version, including prereleases, with its original manifest and HTTPS download URL. Only use indexes you trust. The builder does not download or verify the upstream ZIPs. If a package disappears upstream, the build fails. Identical manifests for the same ID and version merge. Conflicting ones fail the build.

Declare required versions in your own package’s `vpmDependencies`. The catalog does not add transitive dependencies automatically. List any other required packages explicitly if your users do not already have a source for them. A catalog with imported packages can publish before your first GitHub release.

## 3. Check the result

Commit the file to the default branch. Open **Actions → Build VPM listing**. For a manual rebuild, choose **Run workflow**, select the default branch and click **Run workflow** again. Wait for a green check mark.

| Alice's example | What to expect |
| --- | --- |
| `https://alice.github.io/Catalog/` | MyTool and its latest published stable version, or the highest prerelease if there is no stable version |
| `https://alice.github.io/Catalog/index.json` | The full catalog URL for VCC or ALCOMD, with package versions, download links and SHA-256 digests |
| `https://alice.github.io/Catalog/com.alice.mytool/index.json` | A repository for one package, with its own stable ID and all available versions |

The top add button uses the full catalog. Each row adds only that package's repository. A matching `.unitypackage` attachment with the same base filename as the ZIP enables the manual download option.

The website checks for builder and package changes daily. An unchanged site skips deployment. Run the workflow manually for an immediate refresh. To turn off daily checks, set the Actions repository variable `VPM_SCHEDULED_REFRESH` to `false`. See [workflow updates](workflows.md#updating) for pinning and scheduling details.

## Use an existing repository

To add a catalog to a repository that already publishes packages, copy [build-listing.yml](https://github.com/VRCLearn/Template-VPM-Listing/blob/main/.github/workflows/build-listing.yml) into `.github/workflows/` and add `source.json` at the root. Set `githubRepos` to your package repository. The package template already includes the same workflow and a root `source.json`. Edit that file to list your own packages. All repositories to include must be listed explicitly, including your own. A malformed file stops the build.

If your own release workflow publishes using `GITHUB_TOKEN`, dispatch **Build VPM listing** after publishing. GitHub normally suppresses automatic release events from that token. The [package template](package.md) already does this.

## Appearance

Add a `description`, [translations](vpm-localization.md) and an optional `infoLink` with `url` and `text` to your configuration. GitHub links use a branch symbol. Other web links use a globe. The text `Source and documentation` has built-in translations.

A catalog can contain just one package repository. In the [package template](package.md), use a complete root `source.json` to customize the site and list your own repository in `githubRepos`. For an existing site, keep its ID and URL. A file containing only appearance settings is incomplete.

Set optional `theme.color` to a six-digit hex color and `theme.variant` to a Material color scheme. The build generates both light and dark Material 3 colors from the same seed. With no customization, the site uses the defaults of `#6CB6FF` and `vibrant`.

```json
{
    "theme": {
        "color": "#5F8A62",
        "variant": "tonal-spot"
    }
}
```

The variants are `vibrant`, `tonal-spot`, `fidelity`, `monochrome`, `neutral`, `expressive`, `content`, `rainbow`, and `fruit-salad`. Put these fields in `source.json` before building the site.

### Banner and favicon

Both images are optional. Keep local files in `website/` and declare them in `source.json`. This directory stays separate from Unity’s `Assets/` on case-insensitive filesystems.

```json
{
    "bannerUrl": "website/banner.png",
    "bannerDarkUrl": "website/banner-dark.png",
    "faviconUrl": "website/favicon.png",
    "faviconDarkUrl": "website/favicon-dark.png"
}
```

Without a dark image, the corresponding default image is used in both modes. Each dark image requires its default field. Both images follow the page’s Light, Dark, or System appearance setting. The banner keeps the same 5:1 area in every mode.

Use HTTP(S) URLs or files relative to `source.json`. Local banners support AVIF, GIF, JPEG, PNG, and WebP. Local favicons support ICO and PNG. Each local file can be up to 8 MiB and is copied to the published site.
