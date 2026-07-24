import unittest
from unittest.mock import MagicMock, patch

from scripts import backfill_exam_workflow_status, migrate_exam_sets_pk, migrate_questions_to_sheets
from scripts.backfill_exam_workflow_status import build_workflow_status_updates
from scripts.migrate_exam_sets_pk import build_exam_id_updates
from scripts.migrate_questions_to_sheets import build_question_rows
from repositories.sheets_repo import SheetsExamSetRepository, _COLUMNS


def _exam_set_row(exam_set_id, name, exam_id, exam_datetime="", assigned_users="[]", workflow_status=""):
    row = [""] * 22
    row[0] = exam_set_id
    row[1] = name
    row[2] = "T1"
    row[3] = "[]"
    row[4] = assigned_users
    row[6] = exam_datetime
    row[7] = "70"
    row[8] = "active"
    row[9] = "admin"
    row[10] = exam_id
    row[21] = workflow_status
    return row


class MigrationSafetyTests(unittest.TestCase):
    def test_exam_id_backfill_targets_column_k(self):
        rows = [[
            "set-1", "시험", "T1", "[]", "[]", "", "", "70",
            "active", "admin", "",
        ]]
        self.assertEqual(
            build_exam_id_updates(rows),
            [{"range": "exam_sets!K2", "values": [["set-1"]]}],
        )

    def test_existing_exam_id_is_not_overwritten(self):
        rows = [[
            "set-1", "시험", "T1", "[]", "[]", "", "", "70",
            "active", "admin", "exam-1",
        ]]
        self.assertEqual(build_exam_id_updates(rows), [])

    def test_existing_question_id_is_skipped(self):
        data = {
            "team1": [
                {"question_id": "Q-1", "question": "existing"},
                {"question_id": "Q-2", "question": "new"},
            ]
        }
        rows = build_question_rows(data, {"Q-1"})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "Q-2")

    @patch.object(migrate_exam_sets_pk, "_ensure_tab")
    @patch.object(migrate_exam_sets_pk, "SheetsExamSetRepository")
    def test_exam_backfill_dry_run_does_not_write(self, repo_class, ensure_tab):
        repo = repo_class.return_value
        repo._spreadsheet_id = "sheet-copy"
        repo._read_all_rows.return_value = [["set-1"]]
        repo_class._row_to_dict.return_value = {
            "exam_set_id": "set-1",
            "exam_id": "",
        }

        migrate_exam_sets_pk.main([])

        ensure_tab.assert_not_called()
        repo._values.assert_not_called()

    def test_workflow_status_backfill_marks_unused_paper_and_used_sibling(self):
        rows = [
            _exam_set_row("set-1", "시험지", "exam-paper"),
            _exam_set_row("set-1", "시험지 1회차", "exam-round", exam_datetime="2026-08-01T09:00"),
        ]
        col = _COLUMNS["workflow_status"]
        self.assertEqual(
            build_workflow_status_updates(rows),
            [
                {"range": f"exam_sets!{col}2", "values": [["paper"]], "_preview": "paper ← 시험지"},
                {"range": f"exam_sets!{col}3", "values": [["exam_round"]], "_preview": "exam_round ← 시험지 1회차"},
            ],
        )

    def test_workflow_status_backfill_skips_solo_exam_set(self):
        rows = [_exam_set_row("set-1", "단독 시험", "exam-1")]
        self.assertEqual(build_workflow_status_updates(rows), [])

    def test_workflow_status_backfill_skips_when_no_sibling_is_used(self):
        rows = [
            _exam_set_row("set-1", "시험지", "exam-paper"),
            _exam_set_row("set-1", "미정 회차", "exam-round"),
        ]
        self.assertEqual(build_workflow_status_updates(rows), [])

    def test_workflow_status_backfill_skips_fully_tagged_group(self):
        rows = [
            _exam_set_row("set-1", "시험지", "exam-paper", workflow_status="paper"),
            _exam_set_row(
                "set-1", "시험지 1회차", "exam-round",
                exam_datetime="2026-08-01T09:00", workflow_status="exam_round",
            ),
        ]
        self.assertEqual(build_workflow_status_updates(rows), [])

    def test_workflow_status_backfill_only_tags_untagged_member(self):
        # 원본은 이미 이전 실행에서 paper로 표시됐고, 회차만 아직 미표시인 경우
        # 회차 쪽만 새로 exam_round로 채운다(원본을 다시 건드리지 않음).
        rows = [
            _exam_set_row("set-1", "시험지", "exam-paper", workflow_status="paper"),
            _exam_set_row("set-1", "시험지 1회차", "exam-round", exam_datetime="2026-08-01T09:00"),
        ]
        col = _COLUMNS["workflow_status"]
        self.assertEqual(
            build_workflow_status_updates(rows),
            [{"range": f"exam_sets!{col}3", "values": [["exam_round"]], "_preview": "exam_round ← 시험지 1회차"}],
        )

    def test_workflow_status_backfill_skips_used_rows_even_if_sibling_used(self):
        rows = [
            _exam_set_row("set-1", "이미 배정된 시험", "exam-used", assigned_users='["e1"]'),
            _exam_set_row("set-1", "1회차", "exam-round", exam_datetime="2026-08-01T09:00"),
        ]
        self.assertEqual(build_workflow_status_updates(rows), [])

    @patch.object(backfill_exam_workflow_status, "SheetsExamSetRepository")
    def test_workflow_status_backfill_dry_run_does_not_write(self, repo_class):
        # 클래스 전체를 Mock으로 바꾸면 build_workflow_status_updates가 참조하는
        # SheetsExamSetRepository._row_to_dict도 Mock이 되어 실제 파싱 로직을 우회하므로,
        # 실제 정적 메서드를 그대로 되살려 붙인다.
        repo_class._row_to_dict = SheetsExamSetRepository._row_to_dict
        repo = repo_class.return_value
        repo._spreadsheet_id = "sheet-copy"
        repo._read_all_rows.return_value = [
            _exam_set_row("set-1", "시험지", "exam-paper"),
            _exam_set_row("set-1", "1회차", "exam-round", exam_datetime="2026-08-01T09:00"),
        ]

        backfill_exam_workflow_status.main([])

        repo._values.assert_not_called()

    @patch.object(backfill_exam_workflow_status, "SheetsExamSetRepository")
    def test_workflow_status_backfill_apply_writes_batch_update(self, repo_class):
        repo_class._row_to_dict = SheetsExamSetRepository._row_to_dict
        repo = repo_class.return_value
        repo._spreadsheet_id = "sheet-copy"
        repo._read_all_rows.return_value = [
            _exam_set_row("set-1", "시험지", "exam-paper"),
            _exam_set_row("set-1", "1회차", "exam-round", exam_datetime="2026-08-01T09:00"),
        ]
        values_mock = MagicMock()
        repo._values.return_value = values_mock

        backfill_exam_workflow_status.main(["--apply"])

        col = _COLUMNS["workflow_status"]
        values_mock.batchUpdate.assert_called_once_with(
            spreadsheetId="sheet-copy",
            body={"valueInputOption": "RAW", "data": [
                {"range": f"exam_sets!{col}2", "values": [["paper"]]},
                {"range": f"exam_sets!{col}3", "values": [["exam_round"]]},
            ]},
        )

    @patch.object(migrate_questions_to_sheets, "SheetsQuestionRepository")
    @patch.object(migrate_questions_to_sheets, "LocalQuestionRepository")
    def test_question_migration_dry_run_does_not_write(self, local_class, sheets_class):
        local_class.return_value.get_all_questions.return_value = {
            "team1": [{"question_id": "Q-2"}]
        }
        sheets = sheets_class.return_value
        sheets._spreadsheet_id = "sheet-copy"
        sheets._read_all_rows.return_value = []
        sheets_class._dict_to_row = MagicMock(return_value=["team1", "Q-2"])

        migrate_questions_to_sheets.main([])

        sheets._maybe_ensure_tab.assert_not_called()
        sheets._values.assert_not_called()


if __name__ == "__main__":
    unittest.main()
