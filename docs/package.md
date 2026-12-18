# Publish a Unity package

Use [Template-VPM-Package](https://github.com/VRCLearn/Template-VPM-Package) for a new public package and its website. Already publishing ZIPs? The [listing template](listing.md) works with them directly.

## 1. Make the package yours

1. Select **Use this template → Create a new repository**. Clone your new repository and add its root to Unity Hub. The sample targets Unity 2022.3.22f1.
2. In Unity, open **Tools → VRCLearn → Package Example** to confirm the sample compiled. Close Unity before changing the package identity.
3. For a project such as `Alice/MyTool`, rename `Packages/com.vrclearn.example` to `Packages/com.alice.mytool`. Set `name` in that folder's `package.json` to `com.alice.mytool`. Choose a unique lowercase reverse-domain ID and keep it stable across releases.
4. Replace the example display name, version, description, author, email, URL, keywords and license with your own. Set `vpmDependencies` for any required VPM packages. The builder derives the ZIP URL and checksum. Leave `zipSHA256` out of the package manifest. Manual imports use `Assets/<author.name>/<displayName>`. Each name must be a single valid folder name. Spaces inside names are preserved.
5. Replace the sample editor assembly and script with your own assets, assembly name and namespace. New projects should use fresh Unity asset GUIDs to avoid colliding with other copies of the template. Create your new assets in Unity and commit their generated `.meta` files. Preserve existing GUIDs if bringing an existing package.
6. Reopen the project and commit your work, including the updated package lock. Update the README links and the license files that accompany your package. Replace the sample changelog entry with your actual release notes.

The default workflow finds one embedded package under `Packages/`. With several embedded packages, set the `package` input in the release workflow to the relative path you want to publish.

For package releases without a website, omit the root `source.json` and skip Pages setup. The site workflow reports a skip and leaves any previously deployed site online.

For a website, edit the root `source.json` before publishing. Set a unique catalog ID, its name, author, description and public index URL. Replace the example repository in `githubRepos` with your own, such as `["Alice/MyTool"]`. Update or remove the sample translations and artwork. Every catalog uses this file, even when it lists just one package. When your repository is the only source, until the first public release, the workflow checks the configuration and skips deployment. The first release triggers another build.

## 2. Preview the downloadable files

On GitHub select **Actions → Build and publish a VPM package → Run workflow** on your branch. Download the artifact from the completed run. A manual run never creates a tag or publishes a release.

With a root `source.json`, the template also checks that the website can index the finished ZIP before publishing. Use [language and region tags](vpm-localization.md) such as `en-US` for translations. Keep the ZIP within 64 MiB and the generated manifest within 1 MiB.

| File | Purpose |
| --- | --- |
| `com.alice.mytool-1.0.0.zip` | The VPM archive, with `package.json` at its root |
| `com.alice.mytool-1.0.0.unitypackage` | Manual import under `Assets/Alice/My Tool/` for author Alice and display name My Tool |
| `package.json` | Exactly the manifest inside the ZIP |
| `SHA256SUMS.txt` | SHA-256 digests for the other three files |

Choose one installation format for a Unity project. Remove a manual copy before switching to VPM so the same GUIDs are not imported twice. Manual imports do not install VPM dependencies.

The build includes the package directory, plus README, changelog and license documents from the repository root where missing. Dotfiles and `node_modules` are excluded. Unity's hidden `~` directories such as `Samples~` stay in the ZIP and are omitted from manual imports. The builder rejects links, duplicate GUIDs and missing Unity asset metadata. Keep private files outside the package directory.

## 3. Publish a version

1. Set **Settings → Pages → Build and deployment → Source** to **GitHub Actions**. Your repository must allow the publishing workflow to create releases and dispatch the listing workflow.
2. Use a stable version such as `1.0.0` in `package.json`. Include one matching entry in `CHANGELOG.md`, with a real release date and nonempty notes.

```markdown
## [1.0.0] - 2026-12-18

### Added

- Open My Tool from the Unity Tools menu.
```

3. Commit these files to the default branch. Create and push a new tag named exactly `1.0.0` at that commit. Omit the `v` prefix. The tag triggers publication.
4. Check **Releases** for the four attachments and matching notes, then **Actions → Build VPM listing** for a successful deployment. For `Alice/MyTool`, the default site is `https://alice.github.io/MyTool/` and the VPM URL is `https://alice.github.io/MyTool/index.json`.

The release job verifies the tag and files, uploads missing files to its own draft and publishes it only after verifying all four remote assets. It refuses to replace an existing mismatched release. If only Pages failed, rerun **Build VPM listing** from the default branch. Do not move a published tag to retry a deployment.

## Website appearance

Edit the [catalog configuration](listing.md) to add other GitHub repositories, external ZIPs or [selected packages from VPM catalogs](listing.md#select-packages-from-another-vpm-catalog). Set the [banner, favicon and colors](listing.md#appearance) there. Images live under `website/` and stay outside the Unity package.

[Workflow reference](workflows.md) · [Local builds](development.md) · [VPM package format](https://vcc.docs.vrchat.com/vpm/packages/)
