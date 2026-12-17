import {
    argbFromHex,
    Hct,
    hexFromArgb,
    MaterialDynamicColors,
    SchemeVibrant,
    SchemeTonalSpot,
    SchemeFidelity,
    SchemeMonochrome,
    SchemeNeutral,
    SchemeExpressive,
    SchemeContent,
    SchemeRainbow,
    SchemeFruitSalad
} from "@material/material-color-utilities";

export const defaultThemeSourceColor = "#6CB6FF";

export const defaultAppearance = {
    mode: "system",
    sourceColor: defaultThemeSourceColor,
    scheme: "vibrant"
};

const materialColors = new MaterialDynamicColors();
const colorRoles = [
    ...materialColors.allColors,
    materialColors.surfaceVariant(),
    materialColors.shadow(),
    materialColors.scrim(),
    materialColors.surfaceTint()
];

const schemeConstructors = {
    "tonal-spot": SchemeTonalSpot,
    fidelity: SchemeFidelity,
    monochrome: SchemeMonochrome,
    neutral: SchemeNeutral,
    vibrant: SchemeVibrant,
    expressive: SchemeExpressive,
    content: SchemeContent,
    rainbow: SchemeRainbow,
    "fruit-salad": SchemeFruitSalad
} as const;

export function themeColorRoles(sourceColor: string, dark: boolean, name: keyof typeof schemeConstructors = "vibrant"): Record<string, string> {
    const scheme = new schemeConstructors[name](Hct.fromInt(argbFromHex(sourceColor)), dark, 0);
    return Object.fromEntries(colorRoles.map((role) => [
        role.name.replaceAll("_", "-"),
        hexFromArgb(role.getArgb(scheme))
    ]));
}
