import unittest

from footprint_opt15.resolution.matcher import BrandMatcher
from footprint_opt15.validation import checks

MATCHER = BrandMatcher(aliases={"starbucks": {"starbucks"}}, operators={}, threshold=0.85)


def _place(name, country="Turkey", country_code="TR", lat=41.0, lng=29.0,
           status="OPERATIONAL", types=None, city="Istanbul"):
    return {
        "id": "p_" + name.replace(" ", "_"),
        "displayName": {"text": name},
        "formattedAddress": f"{city}, {country}",
        "addressComponents": [
            {"longText": country, "shortText": country_code, "types": ["country", "political"]},
            {"longText": city, "types": ["locality"]},
        ],
        "location": None if lat is None else {"latitude": lat, "longitude": lng},
        "types": types or ["cafe"],
        "businessStatus": status,
        "websiteUri": "https://example.com",
        "googleMapsUri": "https://maps.google.com/?cid=1",
    }


class TestChecks(unittest.TestCase):
    def test_clean_store(self):
        row = checks.validate_place(_place("Starbucks Kanyon"), {"merchant": "Starbucks", "country": "TURKEY"}, MATCHER)
        self.assertEqual(row["merchant_id"], "Starbucks")
        self.assertEqual(row["brand_match_method"], "alias_substring")
        self.assertEqual(row["resolved_country"], "TURKEY")
        self.assertEqual(row["resolved_city"], "Istanbul")
        self.assertEqual(row["location_kind"], "own_store")
        self.assertIsNone(row["dq_flags"])
        self.assertFalse(row["qualifies_for_sizing"])
        self.assertTrue(checks.is_countable(row))

    def test_country_mismatch(self):
        row = checks.validate_place(
            _place("Starbucks Times Square", country="United States", country_code="US"),
            {"merchant": "Starbucks", "country": "TURKEY"}, MATCHER)
        self.assertIn("COUNTRY_MISMATCH", row["dq_flags"])
        self.assertFalse(checks.is_countable(row))

    def test_airport_not_countable(self):
        row = checks.validate_place(
            _place("Starbucks Istanbul Airport Terminal", types=["cafe"]),
            {"merchant": "Starbucks", "country": "TURKEY"}, MATCHER)
        self.assertEqual(row["location_kind"], "airport")
        self.assertFalse(checks.is_countable(row))

    def test_unresolved_brand(self):
        row = checks.validate_place(_place("Random Independent Cafe"), {"merchant": "Starbucks", "country": "TURKEY"}, MATCHER)
        self.assertIsNone(row["merchant_id"])
        self.assertIn("MATCH_UNRESOLVED", row["dq_flags"])
        self.assertFalse(checks.is_countable(row))

    def test_no_geo_flagged(self):
        row = checks.validate_place(_place("Starbucks Nowhere", lat=None), {"merchant": "Starbucks", "country": "TURKEY"}, MATCHER)
        self.assertIn("NO_GEO", row["dq_flags"])


if __name__ == "__main__":
    unittest.main()
