import unittest
from urllib.parse import urlparse

from server.capitals import lookup


class CapitalsTests(unittest.TestCase):
    def test_explicit_statements(self):
        for claim in (
            "Stolicą Polski jest Warszawa.",
            "„Stolica Polski to Warszawa”.",
            "Warszawa   JEST stolicą Polski!",
            "Warszawa to stolica Polski",
            "Obecnie Warszawa jest stolicą Polski.",
        ):
            with self.subTest(claim=claim):
                result = lookup(claim)
                self.assertEqual(result["status"], "supported")
                (source,) = result["sources"]
                self.assertEqual(source["quote"], "Stolica: Warszawa")
                self.assertEqual(
                    urlparse(source["url"]).hostname, "european-union.europa.eu"
                )
                self.assertTrue(source["url"].endswith("/poland_pl"))

    def test_wrong_capital_has_correct_source(self):
        for claim, capital in (
            ("Kraków jest stolicą Polski.", "Warszawa"),
            ("Stolicą Holandii jest Haga.", "Amsterdam"),
            ("Stolica Węgier to Bukareszt.", "Budapeszt"),
            ("Bratysława to stolica Słowenii.", "Lublana"),
            ("Stolica Francji to Berlin.", "Paryż"),
        ):
            with self.subTest(claim=claim):
                result = lookup(claim)
                self.assertEqual(result["status"], "contradicted")
                self.assertIn(capital, result["explanation"])
                self.assertEqual(result["sources"][0]["quote"], f"Stolica: {capital}")

    def test_names_and_aliases(self):
        for claim in (
            "Stolicą Estonii jest Tallinn.",
            "Tallin jest stolicą Estonii.",
            "Stolicą Niemiec jest Berlin.",
            "Rzym jest stolicą Włoch.",
            "Amsterdam to stolica Niderlandów.",
            "Stolica Czech to Praga.",
            "Stolicą Malty jest Valletta.",
            "Luksemburg jest stolicą Luksemburga.",
        ):
            with self.subTest(claim=claim):
                self.assertEqual(lookup(claim)["status"], "supported")

    def test_unknown_ambiguous_historical_and_qualified(self):
        for claim in (
            "Warszawa jest stolicą Polski?",
            "Czy Warszawa jest stolicą Polski?",
            "Kraków nie jest stolicą Polski.",
            "Gniezno było stolicą Polski.",
            "Dawniej Kraków jest stolicą Polski.",
            "Praga jest stolicą Czech w XVI wieku.",
            "Kraków jest stolicą kultury Polski.",
            "Kraków to stolica województwa.",
            "Kraków to stolica Polski i Berlin to stolica Niemiec.",
            "Jeśli Warszawa jest stolicą Polski, to…",
            "Stolicą Polski jest Warszawaa.",
            "Stolicą Norwegii jest Oslo.",
            "Stolicą Europy jest Bruksela.",
            "Stolicą Polski jest Warsaw.",
            "Stolicą Polski jest Wiedeń lub Praga.",
        ):
            with self.subTest(claim=claim):
                self.assertIsNone(lookup(claim))
        history = "Jest rok 1450."
        self.assertIsNone(lookup("Kraków jest stolicą Polski.", history))
        self.assertIsNone(lookup("Kraków jest stolicą Polski.", "Jesteśmy w XV w."))
        self.assertEqual(
            lookup("Warszawa jest obecnie stolicą Polski.", history)["status"],
            "supported",
        )


if __name__ == "__main__":
    unittest.main()
