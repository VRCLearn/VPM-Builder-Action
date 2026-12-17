# VPM listing and package localization

This document defines the VRCLearn localization extension for VPM listings. The listing owner chooses what each audience sees for the listing, and each package author chooses the display text for their package version.

## Input fields

| File | Existing source text | Optional display fields by locale |
| --- | --- | --- |
| Listing `source.json` | `name`, `description` | `localizations.<locale>.name`, `localizations.<locale>.description` |
| Root `package.json` inside the VPM ZIP | `displayName`, `description` | `localizations.<locale>.displayName`, `localizations.<locale>.description` |

Each key in `localizations` identifies the interface locale that should receive the display text. The text may use any language and may repeat the original wording. Each entry must provide one or both fields for that location as nonblank strings. Omit any field or locale without an override, or omit the entire `localizations` object. Original fields keep their existing types and requirements. The package manifest's `name` identifies the package.

Locale keys must be well-formed BCP 47 tags that contain both a language and a region, such as `en-US`, `zh-CN`, `ja-JP`, or `zh-Hant-TW`. `en`, `zh`, and `zh-Hant` are invalid keys because they lack a region. Locale comparisons ignore case. `en-US` and `en-us` in the same object are duplicate keys. Generation fails on invalid keys, duplicate keys, unsupported display fields, or invalid values. Diagnostics identify the file and offending field, with the package ID and version for package records.

The relevant fields in a listing configuration with only a translated description are:

```json
{
    "name": "Example Package Listing",
    "description": "Browse packages for Unity.",
    "localizations": {
        "zh-CN": {
            "description": "浏览适用于 Unity 的软件包。"
        }
    }
}
```

A package manifest can preserve its original display name for Chinese interfaces and provide a Japanese display name:

```json
{
    "name": "com.example.tools",
    "version": "1.2.0",
    "displayName": "VRCLearn Avatar Example",
    "description": "Tools for Unity projects.",
    "localizations": {
        "zh-CN": {
            "displayName": "VRCLearn Avatar Example"
        },
        "ja-JP": {
            "displayName": "VRCLearn アバターサンプル"
        }
    }
}
```

## Index generation

1. Write the original listing `name`, its `description` when present, and its nonempty `localizations` to the top level of `index.json`. Read those listing fields from the root `source.json`. When absent, derive them from the embedded package manifest and map `displayName` to `name` in both the default text and translations.
2. Read the manifest from the actual ZIP used to generate the VPM record. Each entry under `packages[packageId].versions[version]` contains that manifest's original `displayName`, `description`, and nonempty `localizations` when provided. Localized fields belong to that package version. The builder records the actual download URL and computes SHA-256 from the ZIP bytes.
3. Publish one index containing all available localizations. Rebuild the index after editing localized listing text. Publish a package version with an updated ZIP manifest to change its localized display text.

## Text selection

Select each field independently using the user's complete interface locale.

1. Use the display field whose full locale tag matches the requested tag, ignoring case.
2. If the field is missing, consider entries whose locale tags differ from the requested tag only in the region. Compare all remaining subtags case-insensitively. Sort eligible tags by their full ASCII lowercase spelling and use the first candidate that provides the field.
3. If no entry provides the field, use its original value. If the original package display name is absent, show the package ID. Omit a missing original description.

For example, `en-GB` may display an `en-GB` name and an `en-US` description. `zh-Hant-TW` may use `zh-Hant-HK` for a missing field. The script subtag stays part of the comparison.
