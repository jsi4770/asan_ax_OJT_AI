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
    def test_paper_created_via_create_exam_set_is_marked_and_hidden(self):
        exam_sets = FakeExamSets()
        with patch("repositories.question_repo", FakeQuestions({"Q1": "approved"})), \
             patch("repositories.exam_set_repo", exam_sets):
            created = admin_service.create_exam_set("시험지", "T1", ["Q1"])
            visible = admin_service.list_exam_sets()

        self.assertEqual(created["workflow_status"], "paper")
        # 원본 시험지는 일정·배정 대상이 아니므로 시험 관리/응시 현황이 쓰는 목록에서 빠져야 한다.
        self.assertNotIn(created["exam_id"], [row["exam_id"] for row in visible])
        # 시험지 목록(팝업/시험지 생성관리)은 원본이 그대로 보여야 하므로 저장소 자체는 건드리지 않는다.
        self.assertIn(created["exam_id"], [row["exam_id"] for row in exam_sets.list_exam_sets()])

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
        # 같은 exam_set_id를 공유하는 원본 시험지는 여전히 목록에서 제외된다.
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
