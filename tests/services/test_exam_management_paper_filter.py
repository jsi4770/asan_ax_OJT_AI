import unittest
from unittest.mock import patch

from services import admin_service


class FakeQuestions:
    def __init__(self, statuses):
        self.statuses = statuses

    def get_question(self, question_id):
        status = self.statuses.get(question_id)
        return None if status is None else {
            "question_id": question_id,
            "status": status,
        }


class FakeExamSets:
    """exam_set_repo 대역 — create_exam_set()이 받은 data와 뒤이은
    update_exam_set() metadata를 같은 딕셔너리에 병합해 저장한다
    (실제 local_json/sheets_repo가 두 호출을 합쳐 하나의 행으로 만드는 것과 동일)."""

    def __init__(self, exam_sets=None):
        self.exam_sets = exam_sets or []

    def create_exam_set(self, data):
        self.exam_sets.append(data)
        return data

    def list_exam_sets(self):
        return self.exam_sets

    def get_exam(self, exam_id):
        for row in self.exam_sets:
            if row.get("exam_id") == exam_id:
                return row
        return None

    def update_exam_set(self, exam_id, fields):
        for row in self.exam_sets:
            if row.get("exam_id") == exam_id:
                row.update(fields)
                return True
        return False


class ExamManagementPaperFilterTests(unittest.TestCase):
    def test_paper_with_no_round_yet_is_marked_paper_but_stays_visible(self):
        # 아직 이 시험지로 회차를 한 번도 만든 적이 없으면, "이 시험지 아직 시험으로
        # 안 만들었다"를 놓치지 않도록 원본 자체가 목록에 남아 일정 미정으로 뜬다.
        exam_sets = FakeExamSets()
        with patch("repositories.question_repo", FakeQuestions({"Q1": "approved"})), \
             patch("repositories.exam_set_repo", exam_sets):
            created = admin_service.create_exam_set("시험지", "T1", ["Q1"])
            visible = admin_service.list_exam_sets()

        self.assertEqual(created["workflow_status"], "paper")
        self.assertIn(created["exam_id"], [row["exam_id"] for row in visible])

    def test_round_created_via_from_paper_is_marked_and_visible(self):
        exam_sets = FakeExamSets()
        with patch("repositories.question_repo", FakeQuestions({"Q1": "approved"})), \
             patch("repositories.exam_set_repo", exam_sets):
            paper = admin_service.create_exam_set("시험지", "T1", ["Q1"])
            round_ = admin_service.create_exam_round_from_paper(
                paper["exam_set_id"], name="1회차", exam_datetime="2026-08-01T09:00",
            )
            visible = admin_service.list_exam_sets()

        self.assertEqual(round_["workflow_status"], "exam_round")
        visible_ids = [row["exam_id"] for row in visible]
        self.assertIn(round_["exam_id"], visible_ids)
        # 회차를 한 번이라도 만든 뒤에는 원본 시험지는 영구히 목록에서 빠진다.
        self.assertNotIn(paper["exam_id"], visible_ids)

    def test_paper_stays_hidden_even_when_its_round_has_no_date(self):
        # 회차를 만들었지만 그 회차에 아직 일시를 안 넣은 경우에도(회차 자체가 일정
        # 미정으로 떠야 하는 케이스), 원본은 다시 노출되면 안 된다 — 그러면 회차를
        # 만들어 배정을 마친 뒤에도 원본이 계속 일정 미정에 남던 예전 버그가 재발한다.
        exam_sets = FakeExamSets()
        with patch("repositories.question_repo", FakeQuestions({"Q1": "approved"})), \
             patch("repositories.exam_set_repo", exam_sets):
            paper = admin_service.create_exam_set("시험지", "T1", ["Q1"])
            round_ = admin_service.create_exam_round_from_paper(
                paper["exam_set_id"], name="1회차",
            )
            visible = admin_service.list_exam_sets()

        self.assertEqual(round_.get("exam_datetime"), "")
        visible_ids = [row["exam_id"] for row in visible]
        self.assertIn(round_["exam_id"], visible_ids)
        self.assertNotIn(paper["exam_id"], visible_ids)

    def test_legacy_rows_without_workflow_status_stay_visible(self):
        legacy_row = {
            "exam_set_id": "set-legacy",
            "exam_id": "exam-legacy",
            "name": "예전 시험",
            "team_code": "T1",
            "question_ids": ["Q1"],
            "assigned_users": [],
        }
        exam_sets = FakeExamSets([legacy_row])
        with patch("repositories.exam_set_repo", exam_sets):
            visible = admin_service.list_exam_sets()
        self.assertIn("exam-legacy", [row["exam_id"] for row in visible])


if __name__ == "__main__":
    unittest.main()
