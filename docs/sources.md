# Website components and notices

DesktopList is a first-party component of VPM Builder. Its source, table styles and page-scrolling support live in `components/` and are covered by this repository's [MIT or Apache-2.0 license](../README.md#license).

The website bundles [Material Web](https://github.com/material-components/material-web) (Apache-2.0), [React and React DOM](https://github.com/facebook/react) (MIT) and [OverlayScrollbars](https://github.com/KingSora/OverlayScrollbars) (MIT). The build writes the applicable notices and license texts to `material-licenses.txt`. The OverlayScrollbars npm archive omits its license, so the build includes the [license from its release tag](https://github.com/KingSora/OverlayScrollbars/blob/v2.17.0/LICENSE).

The language, appearance, website, avatar, world and sort icons are [Google Material Symbols Rounded](https://github.com/google/material-design-icons/tree/e083cc60a0828fdd3b404cea0cb8a5b900e9c23e) under Apache-2.0. The unmodified [GitHub brand icon](https://fontawesome.com/icons/github?f=brands&s=solid) by Fonticons, Inc. is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

[Material Color Utilities](https://github.com/material-foundation/material-color-utilities) (Apache-2.0) generates the palettes. [esbuild](https://github.com/evanw/esbuild) (MIT) bundles the components, and [Playwright](https://github.com/microsoft/playwright) (Apache-2.0) runs browser checks.

Publishers can replace or omit the example artwork. The site license does not change the licenses of packages in a catalog.
