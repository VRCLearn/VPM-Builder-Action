from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.localize_vpm_index import LISTING_FIELDS, PACKAGE_FIELDS, listing_metadata, read_object, validate_localizations


class LocalizeVpmIndexTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.directory = Path(workspace.name)

    def test_omits_unprovided_listing_fields(self):
        index = {"description": "Old", "localizations": {"en-US": {"name": "Old"}}}
        listing_metadata(index, {})
        self.assertEqual(index, {})

    def test_validates_full_language_tags_and_field_shapes(self):
        for tag in ("en-US", "zh-Hant-TW", "es-419", "sl-IT-rozaj", "en-US-u-ca-gregory"):
            with self.subTest(tag=tag):
                localizations = {tag: {"name": "Example"}}
                self.assertEqual(validate_localizations(
                    {"localizations": localizations}, "source.json", LISTING_FIELDS,
                ), localizations)
        for tag in ("en", "zh-Hant", "en_US", "zh--CN", "fr-FR-FR", "sl-IT-rozaj-rozaj", "en-US-u-co-u-cal"):
            with self.subTest(tag=tag):
                with self.assertRaisesRegex(ValueError, "containing language and region"):
                    validate_localizations({"localizations": {tag: {"name": "Example"}}}, "source.json", LISTING_FIELDS)
        for fields, expected in (
            ({"name": "Wrong key"}, "unsupported"),
            ({"description": "  "}, "nonblank"),
            ({"description": 5}, "nonblank"),
            ({}, "at least one"),
            (None, "JSON object"),
        ):
            with self.subTest(fields=fields):
                with self.assertRaisesRegex(ValueError, expected):
                    validate_localizations({"localizations": {"en-US": fields}}, "package.json", PACKAGE_FIELDS)

    def test_reports_repeated_json_member_even_before_case_normalization(self):
        source = self.directory / "source.json"
        source.write_text('{"localizations":{"en-US":{"name":"One"},"en-US":{"name":"Two"}}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"source\.json\.localizations\.en-US is duplicated"):
            validate_localizations(read_object(source), "source.json", LISTING_FIELDS)
        with self.assertRaisesRegex(ValueError, r"source\.json\.localizations\.en-us duplicates en-US"):
            validate_localizations(
                {"localizations": {"en-US": {"name": "One"}, "en-us": {"description": "Two"}}},
                "source.json", LISTING_FIELDS,
            )
