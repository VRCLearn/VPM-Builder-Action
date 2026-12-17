# Site sources and build tools

VRCLearn publishes this repository under [MIT or Apache-2.0](../LICENSE). The page uses native HTML controls, local styles and JavaScript, and SVG symbols drawn for this site. The table styles in `site/desktop-list.css` and the theme settings in `tools/theme.ts` adapt first-party ALCOMD work under the same choice of licenses. The static site includes the three license files alongside the page.

The build uses [Material Color Utilities](https://github.com/material-foundation/material-color-utilities) (Apache-2.0) for custom palettes and [esbuild](https://github.com/evanw/esbuild) (MIT) to load the palette code in Node. [Playwright](https://github.com/microsoft/playwright) (Apache-2.0) drives browser checks. These tools run on the build or test machine. The generated page includes no third-party JavaScript, font files or icon libraries.

The example banners and icon identify VRCLearn. Publishers can supply their own images or omit them. The site license does not change the licenses of packages in a catalog.
