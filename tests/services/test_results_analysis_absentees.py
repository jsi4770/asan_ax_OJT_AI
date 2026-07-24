import unittest
from unittest.mock import patch

from services import admin_service


class FakeResults:
    def __init__(self, results):
        self._results = results

    def get_all_results(self):
        return {r["result_id"]: r for r in self._results}


class FakeTeams:
    def __init__(self, teams):
        self._teams = teams

    def list_teams(self):
        return self._teams


class FakeExamSets:
    def __init__(self, sets):
        self._sets = sets

    def list_exam_sets(self):
        return self._sets


class FakeUsers:
    def __init__(self, users):
        self._users = {u["employee_id"]: u for u in users}

    def find_user(self, employee_id):
        return self._users.get(employee_id)


class ResultsAnalysisAbsenteeTests(unittest.TestCase):
    def setUp(self):
        self.exam_meta = [{
            "exam_id": "exam-1",
            "exam_set_id": "set-1",
            "name": "2024년 3분기 OJT",
            "team_code": "T1",
            "assigned_users": ["2024001", "2024005"],
            "exam_datetime": "2026-07-25T09:00",
            "pass_score": 70,
        }]
        self.result_rows = [{
            "result_id": "r1",
            "exam_id": "exam-1",
            "employee_id": "2024001",
            "name": "응시자1",
            "team_code": "T1",
            "score": 80,
            "pass": True,
            "submitted_at": "2026-07-25T10:00:00",
            "results": [{"category": "공통", "difficulty": "하", "correct": True}],
        }]

    def test_assigned_but_not_submitted_user_appears_as_unsubmitted_taker(self):
        with patch("repositories.result_repo", FakeResults(self.result_rows)), \
             patch("repositories.team_repo", FakeTeams([{"team_code": "T1", "team_name": "1팀"}])), \
             patch("repositories.exam_set_repo", FakeExamSets(self.exam_meta)), \
             patch("repositories.user_repo", FakeUsers([{"employee_id": "2024005", "name": "응시자5"}])):
            data = admin_service.fetch_results_analysis()

        exam = data["exams"][0]
        self.assertEqual(exam["taker_count"], 1)
        self.assertEqual(exam["absent_count"], 1)
        # 응시자 목록에는 배정된 두 명이 모두 나와야 한다 — 제출한 사람만 남기고
        # 누락시키면 안 된다.
        self.assertEqual(len(exam["takers"]), 2)

        by_id = {t["employee_id"]: t for t in exam["takers"]}
        self.assertTrue(by_id["2024001"]["submitted"])
        self.assertEqual(by_id["2024001"]["score"], 80)

        absent = by_id["2024005"]
        self.assertFalse(absent["submitted"])
        self.assertEqual(absent["name"], "응시자5")
        self.assertIsNone(absent["score"])
        self.assertEqual(absent["results"], [])

    def test_average_score_ignores_unsubmitted_placeholder(self):
        with patch("repositories.result_repo", FakeResults(self.result_rows)), \
             patch("repositories.team_repo", FakeTeams([{"team_code": "T1", "team_name": "1팀"}])), \
             patch("repositories.exam_set_repo", FakeExamSets(self.exam_meta)), \
             patch("repositories.user_repo", FakeUsers([{"employee_id": "2024005", "name": "응시자5"}])):
            data = admin_service.fetch_results_analysis()

        # 미제출 placeholder를 0점으로 잘못 합산하면 40.0이 되어버린다 — 실제 제출자 1명
        # 기준 평균(80.0)이 그대로 유지돼야 한다.
        self.assertEqual(data["exams"][0]["avg_score"], 80.0)

    def test_taker_date_uses_kst_not_utc_calendar_day(self):
        # UTC 16:20(=KST 다음날 새벽 1:20)에 제출된 결과는 실제 응시한 KST 날짜(다음날)로
        # 보여야 한다. submitted_at은 UTC로 저장되므로 그대로 잘라 쓰면 하루 전으로 보인다.
        result_rows = [{
            **self.result_rows[0],
            "submitted_at": "2026-07-24T16:20:23.094109+00:00",
        }]
        with patch("repositories.result_repo", FakeResults(result_rows)), \
             patch("repositories.team_repo", FakeTeams([{"team_code": "T1", "team_name": "1팀"}])), \
             patch("repositories.exam_set_repo", FakeExamSets(self.exam_meta)), \
             patch("repositories.user_repo", FakeUsers([{"employee_id": "2024005", "name": "응시자5"}])):
            data = admin_service.fetch_results_analysis()

        taker = next(t for t in data["exams"][0]["takers"] if t["employee_id"] == "2024001")
        self.assertEqual(taker["date"], "2026-07-25")

    def test_fully_submitted_exam_has_no_absentee_rows(self):
        exam_meta = [{**self.exam_meta[0], "assigned_users": ["2024001"]}]
        with patch("repositories.result_repo", FakeResults(self.result_rows)), \
             patch("repositories.team_repo", FakeTeams([{"team_code": "T1", "team_name": "1팀"}])), \
             patch("repositories.exam_set_repo", FakeExamSets(exam_meta)), \
             patch("repositories.user_repo", FakeUsers([])):
            data = admin_service.fetch_results_analysis()

        exam = data["exams"][0]
        self.assertEqual(exam["absent_count"], 0)
        self.assertEqual(len(exam["takers"]), 1)
        self.assertTrue(exam["takers"][0]["submitted"])


if __name__ == "__main__":
    unittest.main()
