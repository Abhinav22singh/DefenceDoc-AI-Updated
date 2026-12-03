import unittest

from src.multilingual.lang_detect import detect_language_and_script
from src.multilingual.multilingual_text import (
    normalize_unicode_text,
    prepare_multilingual_page,
    tokenize_multilingual,
)


class MultilingualTests(unittest.TestCase):
    def test_english_detection(self):
        res = detect_language_and_script("Public procurement policy requires written approval.")
        self.assertEqual(res["script"], "Latin")
        self.assertEqual(res["language"], "en")
        self.assertFalse(res["is_mixed"])
        self.assertGreater(res["confidence"], 0.8)

    def test_hindi_detection(self):
        res = detect_language_and_script("यह सार्वजनिक नीति के अंतर्गत स्वीकृत है और आवश्यक है।")
        self.assertEqual(res["script"], "Devanagari")
        self.assertEqual(res["language"], "hi")
        self.assertFalse(res["is_mixed"])

    def test_bengali_detection(self):
        res = detect_language_and_script("সরকারি ক্রয় নীতিমালা অনুযায়ী অনুমোদন প্রয়োজন।")
        self.assertEqual(res["script"], "Bengali")
        self.assertEqual(res["language"], "bn")
        self.assertFalse(res["is_mixed"])

    def test_gujarati_detection(self):
        res = detect_language_and_script("જાહેર ખરીદી નીતિ મુજબ મંજૂરી જરૂરી છે.")
        self.assertEqual(res["script"], "Gujarati")
        self.assertEqual(res["language"], "gu")
        self.assertFalse(res["is_mixed"])

    def test_marathi_detection(self):
        res = detect_language_and_script("सार्वजनिक खरेदी धोरण आणि नियम येथे लागू आहेत.")
        self.assertEqual(res["script"], "Devanagari")
        self.assertEqual(res["language"], "mr")
        self.assertFalse(res["is_mixed"])

    def test_ambiguous_devanagari_returns_unknown_language(self):
        res = detect_language_and_script("कखगघ चछजझ")
        self.assertEqual(res["script"], "Devanagari")
        self.assertEqual(res["language"], "unknown")
        self.assertLess(res["confidence"], 0.6)

    def test_mixed_language_text(self):
        res = detect_language_and_script("Procurement policy अनुमोदन और समीक्षा के लिए है।")
        self.assertTrue(res["is_mixed"])
        self.assertIn(res["script"], {"Latin", "Devanagari"})

    def test_empty_text(self):
        res = detect_language_and_script("   \n\t  ")
        self.assertEqual(res, {"language": "unknown", "script": "Unknown", "is_mixed": False, "confidence": 0.0})

    def test_unknown_script(self):
        res = detect_language_and_script("Αυτό είναι ελληνικό κείμενο")
        self.assertEqual(res["script"], "Unknown")
        self.assertEqual(res["language"], "unknown")
        self.assertEqual(res["confidence"], 0.0)

    def test_unicode_preservation_and_page_metadata(self):
        original = "সরকারি নীতি 2026  \t  और नीति"
        cleaned = normalize_unicode_text(original)
        self.assertIn("সরকারি", cleaned)
        self.assertIn("नीति", cleaned)
        tokens = tokenize_multilingual(cleaned)
        self.assertIn("সরকারি", tokens)
        self.assertIn("2026", tokens)

        page = prepare_multilingual_page({"document_id": "doc1", "page_number": 1, "text": "সরকারি নীতিমালা"})
        self.assertEqual(page["language"], "bn")
        self.assertEqual(page["script"], "Bengali")
        self.assertEqual(page["text"], "সরকারি নীতিমালা")


if __name__ == "__main__":
    unittest.main()
