import unittest

from app.query_parser import deterministic_parse_query


class DeterministicParserTests(unittest.TestCase):
    def test_name_lookup_queries(self):
        queries = [
            "kyal oliver",
            "tamer calamawy",
            "john d smith",
            "maria-rose allen",
            "alex o'neil",
            "elena petrova",
        ]
        for query in queries:
            with self.subTest(query=query):
                result = deterministic_parse_query(query)
                self.assertEqual(result["parser_mode"], "deterministic_name")
                self.assertGreaterEqual(result["confidence"], 0.95)
                self.assertEqual(result["parsed_filters"]["q"], query)

    def test_role_location_skill_patterns(self):
        cases = [
            ("find principal data engineers in germany with spark and aws", "Principal Data Engineer", "Germany", "Spark"),
            ("data engineers in usa with python", "Data Engineer", "United States", "Python"),
            ("lead data architects in canada with sql", "Lead Data Architect", "Canada", "SQL"),
            ("find software engineers in uk with java", "Software Engineer", "United Kingdom", "Java"),
            ("hpc system administrators in us with hpc", "HPC System Administrator", "United States", "HPC"),
            ("project managers in india with data visualization", "Project Manager", "India", "Data Visualization"),
        ]
        for query, role, country, skill in cases:
            with self.subTest(query=query):
                result = deterministic_parse_query(query)
                self.assertIn(result["parser_mode"], {"deterministic_role_location_skill", "deterministic_partial"})
                self.assertEqual(result["parsed_filters"]["role"], role)
                self.assertIn(country, result["parsed_filters"]["locations"])
                self.assertIn(skill, result["parsed_filters"]["skills_any"])

    def test_industry_detection_patterns(self):
        cases = [
            ("find data engineers in finance", "Financial Services"),
            ("software engineers in healthcare", "Hospital & Health Care"),
            ("project manager for non-profit organizations", "Non-Profit"),
            ("data engineer in technology companies", "Information Technology and Services"),
            ("hpc admins in financial services", "Financial Services"),
            ("analytics roles in hospitals", "Hospital & Health Care"),
        ]
        for query, industry in cases:
            with self.subTest(query=query):
                result = deterministic_parse_query(query)
                self.assertIn(industry, result["parsed_filters"]["industries"])

    def test_partial_or_unknown_queries(self):
        queries = [
            "need help",
            "good talent",
            "profiles for team",
            "best candidates",
            "who is available",
            "interesting people",
        ]
        for query in queries:
            with self.subTest(query=query):
                result = deterministic_parse_query(query)
                self.assertIn(result["parser_mode"], {"deterministic_partial", "deterministic_unknown"})
                self.assertLessEqual(result["confidence"], 0.52)


if __name__ == "__main__":
    unittest.main()
