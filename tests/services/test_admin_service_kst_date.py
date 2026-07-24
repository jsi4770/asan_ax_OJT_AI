import unittest
from unittest.mock import patch

from services import admin_service


class FakeResults:
    def __init__(self, results):
        self._results = results

    def get_all_results(self):
        return {r["result_id"]: r for r in self._results}


class SubmittedDateKstTests(unittest.TestCase):
    def test_utc_late_night_rolls_over_to_next_kst_day(self):
        # KST는 UTC+9라서 UTC 15:00~23:59 제출 건은 KST로는 다음날 00:00~08:59다.
        self.assertEqual(
            admin_service._submitted_date_kst("2026-07-24T16:20:23.094109+00:00"),
            "2026-07-25",
        )

    def test_utc_daytime_stays_on_same_kst_day(self):
        self.assertEqual(
            admin_service._submitted_date_kst("2026-07-24T01:00:00+00:00"),
            "2026-07-24",
        )

    def test_naive_string_without_offset_is_treated_as_utc(self):
        self.assertEqual(
            admin_service._submitted_date_kst("2026-07-24T16:20:23"),
            "2026-07-25",
        )

    def test_empty_string_returns_empty(self):
        self.assertEqual(admin_service._submitted_date_kst(""), "")

    def test_malformed_string_falls_back_to_raw_prefix(self):
        self.assertEqual(admin_service._submitted_date_kst("not-a-date"), "not-a-date")


class FetchLogsKstDateTests(unittest.TestCase):
    def test_logs_date_uses_kst_not_utc_calendar_day(self):
        result_rows = [{
            "result_id": "r1",
            "employee_id": "2024002",
            "name": "김철수",
            "team_code": "T2",
            "score": 8,
            "pass": False,
            "submitted_at": "2026-07-24T16:20:23.094109+00:00",
            "results": [],
        }]
        with patch("repositories.result_repo", FakeResults(result_rows)):
            data = admin_service.fetch_logs()

        self.assertEqual(data["logs"][0]["date"], "2026-07-25")


if __name__ == "__main__":
    unittest.main()
