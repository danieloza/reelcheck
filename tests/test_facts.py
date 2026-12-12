import unittest
from urllib.parse import urlparse

from server.facts import lookup

REEL = "W Polsce średnioroczna inflacja w 2024 roku spadła z 11,4% do 3,6%."


class FactsTests(unittest.TestCase):
    def test_polish_recording_with_followup_question(self):
        clip = "Według danych z Polski, w 2024 roku inflacja spadła z 11,4% do 3,6%."
        self.assertEqual(lookup(clip)["status"], "supported")
        context = clip + " Czy to znaczy, że ceny spadły?"
        self.assertEqual(
            lookup("Ceny spadły o 7,8%.", context)["status"], "contradicted"
        )
        self.assertIsNone(
            lookup("Ceny spadły o 7,8%.", clip + " A jak było w Austrii?")
        )

    def test_reel_and_comment_are_separate(self):
        comment = (
            "Czyli średnio zakupy w Polsce w 2024 były o 7,8% tańsze niż rok wcześniej."
        )
        self.assertEqual(lookup(REEL)["status"], "supported")
        for context in ("", REEL):
            result = lookup(comment, context)
            self.assertEqual(result["status"], "contradicted")
            self.assertIn("wzrosły o 3,6%", result["explanation"])
            self.assertIn("7,8 p.p.", result["explanation"])
            (source,) = result["sources"]
            self.assertEqual(urlparse(source["url"]).hostname, "stat.gov.pl")
            self.assertIn("2023 | 111,4", source["quote"])
            self.assertIn("2024 | 103,6", source["quote"])
        self.assertIsNone(lookup("Dla mnie to nadal za drogo.", REEL))
        local = "A w samym Krakowie ceny żywności wzrosły o 6% w tym czasie."
        self.assertEqual(lookup(local, REEL)["status"], "unknown")
        self.assertIsNone(lookup(local))

    def test_rate_is_distinct_from_change_in_rate(self):
        for claim, expected in [
            ("Inflacja spadła o 7,8 punktu procentowego.", "supported"),
            ("Inflacja spadła o 7,8 p.p.", "supported"),
            ("Inflacja spadła o 7,8 punktów procentowych.", "supported"),
            ("Inflacja spadła o 3,6 pp.", "contradicted"),
            ("Ceny spadły o 7,8%.", "contradicted"),
            ("Ceny wzrosły średnio o 3,6%.", "supported"),
            ("Inflacja wzrosła z 11,4% do 3,6%.", "contradicted"),
            ("Inflacja spadła z 15,0% do 3,6%.", "contradicted"),
            ("Inflacja spadła z 11,4 proc. do 3,6 proc.", "supported"),
            ("Inflacja spadła z 11,4 do 3,6 procent.", "supported"),
            ("Inflacja spadła z 11 przecinek 4 do 3 przecinek 6 procent.", "supported"),
            ("Inflacja spadła do 7,8%.", "contradicted"),
            ("Inflacja spadła.", "supported"),
            ("Ceny spadły.", "contradicted"),
        ]:
            with self.subTest(claim=claim):
                self.assertEqual(lookup(claim, REEL)["status"], expected)

    def test_historical_rates_and_flat_prices(self):
        for claim, expected in [
            ("Inflacja w Polsce w 1950 r. wyniosła 7,5%.", "supported"),
            ("W Polsce inflacja w 1990 wyniosła 585,8%.", "supported"),
            ("W 2014 roku ceny w Polsce wzrosły.", "contradicted"),
            ("W Polsce w 2015 roku ceny spadły o 0,9%.", "supported"),
            ("W 2015 roku inflacja w Polsce wyniosła −0,9%.", "supported"),
            ("W Polsce inflacja w 2022 wyniosła 14,4%.", "supported"),
            ("W 2023 r. inflacja w Polsce wyniosła 3,6%.", "contradicted"),
            ("W Polsce inflacja w 2025 roku wynosiła 3.6 %.", "supported"),
            ("W Polsce inflacja w 2025 r. spadła do 3,6%.", "contradicted"),
        ]:
            with self.subTest(claim=claim):
                self.assertEqual(lookup(claim)["status"], expected)

    def test_ambiguous_context_cannot_supply_location_or_year(self):
        claim = "Czyli ceny spadły o 7,8%."
        self.assertEqual(lookup(claim, REEL)["status"], "contradicted")
        for context in (
            "",
            "Polska w 2024 r.",
            REEL + " Rozważmy też Niemcy.",
            "W Niemczech w 2024 roku ceny wzrosły o 3,6%.",
        ):
            self.assertIsNone(lookup(claim, context))
        self.assertIsNone(lookup("W 2024 roku inflacja wyniosła 3,6%."))
        self.assertIsNone(lookup("W Polsce w 2026 roku inflacja wyniosła 3,6%.", REEL))
        self.assertIsNone(lookup("W Polsce w 1950 roku inflacja spadła.", REEL))

    def test_no_verdict_on_out_of_scope_statements(self):
        for claim in (
            "W Krakowie ceny wzrosły o 3,6%.",
            "W Polsce w 2024 roku w Warszawie ceny wzrosły o 3,6%.",
            "W Polsce w 2024 roku ceny jaj wzrosły o 3,6%.",
            "W Polsce inflacja bazowa wyniosła 3,6%.",
            "W Polsce w grudniu 2024 roku inflacja wyniosła 3,6%.",
            "W Polsce w 2024 roku inflacja nie wyniosła 3,6%.",
            "To kłamstwo, że w Polsce w 2024 inflacja wyniosła 3,6%.",
            "Czy inflacja w Polsce w 2024 wyniosła 3,6%?",
            "W Polsce w 2024 roku inflacja wyniosła 3,6%?",
            "W Polsce w 2024 roku inflacja wyniosła 3,6%, a ceny spadły.",
            "W Polsce inflacja wyniosła 3,6% w 2024 i w 2025 r.",
            "Inflacja spadła o 7,8%.",
            "Ceny spadły o 7,8 p.p.",
            "W Polsce inflacja w 2024 roku wyniosła około 4%.",
            "Ceny wzrosły o 1,000%.",
            "W Polsce w 2024 r. inflacja wyniosła 3,6% €",
            "W Polsce w 2024 roku inflacja wyniosła " + "9" * 10000 + "%",
        ):
            with self.subTest(claim=claim[:90]):
                self.assertIsNone(lookup(claim, REEL))

    def test_rounded_figures_are_not_a_contradiction(self):
        for claim, expected in [
            ("W Polsce w 2022 roku inflacja wyniosła 14%.", "supported"),
            ("W Polsce inflacja w 2024 wyniosła 4%.", "supported"),
            ("W Polsce w 2023 roku ceny wzrosły o 11%.", "supported"),
            ("W Polsce w 2024 roku inflacja spadła z 11% do 4%.", "supported"),
            ("W Polsce w 2015 roku ceny spadły o 1%.", "supported"),
            (
                "W Polsce w 2024 roku średnioroczna inflacja wyniosła 3%.",
                "contradicted",
            ),
            ("W Polsce w 2022 roku inflacja wyniosła 14,0%.", "contradicted"),
        ]:
            with self.subTest(claim=claim):
                result = lookup(claim)
                self.assertEqual(result["status"], expected)
                rounded = expected == "supported"
                self.assertEqual("zaokrągl" in result["explanation"], rounded)
        self.assertNotIn("zaokrągl", lookup(REEL)["explanation"])

    def test_monthly_reading_depends_on_the_measure(self):
        for claim, months in [
            ("W Polsce w 2022 roku inflacja wyniosła 16,6%.", ["grudzień 2022"]),
            ("W 2022 roku ceny w Polsce wzrosły o 16,6%.", ["grudzień 2022"]),
            ("Inflacja w Polsce w 2023 roku wyniosła 18,4%.", ["luty 2023"]),
            ("W Polsce w 2024 roku inflacja wyniosła 4,7%.", ["grudzień 2024"]),
            (
                "W Polsce w 2023 roku inflacja spadła z 18,4% do 6,2%.",
                ["luty 2023", "grudzień 2023"],
            ),
            (
                "W Polsce w 2024 roku inflacja spadła o 1,5 p.p.",
                ["grudzień 2023", "grudzień 2024"],
            ),
            # The annual average did not move in 2025, December to December did.
            (
                "W Polsce w 2025 roku inflacja spadła.",
                ["grudzień 2024", "grudzień 2025"],
            ),
            # Prices fell by 0.6% on average and rose by 0.8% December to December.
            ("W 2016 roku ceny w Polsce wzrosły.", ["grudzień 2016"]),
        ]:
            with self.subTest(claim=claim):
                result = lookup(claim)
                self.assertEqual(result["status"], "ambiguous")
                self.assertTrue(result["explanation"].startswith("To zależy od miary."))
                for month in months:
                    self.assertIn(month, result["explanation"])
                annual, monthly = result["sources"]
                self.assertNotEqual(annual["url"], monthly["url"])
                self.assertEqual(urlparse(monthly["url"]).hostname, "stat.gov.pl")
        quote = lookup("W Polsce w 2022 roku inflacja wyniosła 16,6%.")["sources"][1]
        self.assertIn("grudzień 2022 | 116,6", quote["quote"])

    def test_figures_outside_every_measure_stay_contradicted(self):
        for claim in (
            "W Polsce w 2022 roku inflacja wyniosła 30%.",
            "W Polsce w 2022 roku średnioroczna inflacja wyniosła 16,6%.",
            "W Polsce w 2022 roku średnia roczna inflacja wyniosła 16,6%.",
            "W 2022 roku ceny w Polsce spadły o 16,6%.",
            "W Polsce w 2023 roku inflacja wzrosła z 18,4% do 6,2%.",
            # The right two months in the wrong order.
            "W Polsce w 2023 roku inflacja wzrosła z 6,2% do 18,4%.",
            "W Polsce w 2024 roku inflacja spadła o 3,6 p.p.",
            "W 2014 roku ceny w Polsce wzrosły.",
            "W Polsce w 1970 roku inflacja wyniosła 5%.",
        ):
            with self.subTest(claim=claim):
                self.assertEqual(lookup(claim)["status"], "contradicted")


if __name__ == "__main__":
    unittest.main()
