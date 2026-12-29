# VPM Builder Action

Build Unity packages and publish searchable VRChat Package Manager catalogs on GitHub Pages. The builder reads package manifests from release attachments, ZIPs and public VPM indexes. It requires no Unity installation or VRChat SDK on the runner.

| Starting point | What it provides |
| --- | --- |
| [Package template](https://github.com/VRCLearn/Template-VPM-Package) | Use Package Maker in Unity to create a package or convert an asset folder, then configure the release workflow and VPM catalog. [Package guide](https://github.com/VRCLearn/VPM-Template-Docs/blob/main/en-US/package.md) |
| [Listing template](https://github.com/VRCLearn/Template-VPM-Listing) | A catalog for GitHub releases, direct ZIPs and selected packages from VPM indexes. [Listing guide](https://github.com/VRCLearn/VPM-Template-Docs/blob/main/en-US/listing.md) |

[Documentation in five languages](https://github.com/VRCLearn/VPM-Template-Docs)

## Workflows

Both entry points are reusable GitHub.com workflows called from a job. Both templates use the same site workflow. The root `source.json` defines the catalog. Omit it to skip site builds. The package publisher and the website can also be used independently.

| Workflow | Result |
| --- | --- |
| [release-package.yml](.github/workflows/release-package.yml) | A VPM ZIP, a manual UnityPackage, a manifest and SHA-256 checksums. A new tag publishes the matching changelog entry as a release or prerelease. |
| [build-listing.yml](.github/workflows/build-listing.yml) | A full repository index, individual package indexes and a localized static site. |

[Package and catalog fields](https://github.com/VRCLearn/VPM-Template-Docs/blob/main/en-US/fields.md) · [Workflow reference](https://github.com/VRCLearn/VPM-Template-Docs/blob/main/en-US/workflows.md) · [Localization](https://github.com/VRCLearn/VPM-Template-Docs/blob/main/en-US/vpm-localization.md) · [Local verification](docs/development.md) · [Source and dependency notes](docs/sources.md)

## License

Choose either the [MIT License](LICENSE-MIT) or the [Apache License 2.0](LICENSE-APACHE) (`MIT OR Apache-2.0`). Packages retain their own licenses.
