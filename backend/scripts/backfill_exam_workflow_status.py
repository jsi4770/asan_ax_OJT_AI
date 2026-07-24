"""
exam_sets 시트의 기존 행 중 "시험지 원본인데 일정·배정 없이 방치된" 행에
workflow_status="paper"를 소급 기록한다.

배경: admin_service.create_exam_set()/create_exam_round_from_paper()는 이제 새로 만드는
행마다 workflow_status(paper/exam_round)를 기록하고, list_exam_sets()가 "paper"인 행을
시험 생성관리·응시 현황 목록에서 제외한다(CLAUDE.md "시험지 원본(workflow_status=paper)은
시험 관리·응시 현황 목록에서 항상 제외할 것" 참고). 하지만 이 필드가 생기기 전에 이미
만들어진 행에는 workflow_status가 없어 하위 호환으로 계속 노출되므로, 관리자가 예전에
만든 시험지에서 회차를 뽑아 일정·배정을 마쳤어도 원본 행은 "일정 미정"에 영구히 남는다.

이 스크립트는 다음 조건을 모두 만족하는 행에만 workflow_status="paper"를 채운다(보수적 판단).

- 같은 exam_set_id를 가진 다른 행이 하나 이상 더 있다 (이 시험지에서 회차가 파생된 적이 있다).
- 이 행 자체는 exam_datetime도 assigned_users도 비어 있다 (실제 시험으로 쓰인 적이 없다).
- 같은 그룹의 다른 행 중 최소 하나는 exam_datetime 또는 assigned_users가 채워져 있다
  (즉 실제로 사용된 회차가 존재해, 이 행은 그 회차가 파생된 원본이라고 볼 수 있다).

exam_set_id가 단독(그룹에 한 행뿐)인 경우는 건드리지 않는다 — 회차 개념이 생기기 전 방식으로
만들어 이미 일정·배정이 붙은 단독 시험일 수 있어, 잘못 표시하면 실제 시험이 화면에서 사라진다.
이미 workflow_status가 채워진 행(이 스크립트를 다시 돌리거나, 수정 이후 새로 만든 행)도 건드리지 않는다.

실행: cd backend && python scripts/backfill_exam_workflow_status.py [--apply]

사전 조건:
- GOOGLE_SHEETS_ID (또는 GOOGLE_EXAM_SETS_SHEET_ID) 환경변수로 대상 시트 지정
- credentials/service_account.json 또는 GOOGLE_SERVICE_ACCOUNT_JSON 환경변수로 인증
- 서비스 계정에 해당 시트 편집자 권한 부여
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from repositories.sheets_repo import SheetsExamSetRepository, SHEET_TAB, _COLUMNS


def _is_used(data: dict) -> bool:
    return bool(data.get("exam_datetime")) or bool(data.get("assigned_users"))


def build_workflow_status_updates(rows: list[list]) -> list[dict]:
    parsed = [
        (row_no, SheetsExamSetRepository._row_to_dict(row))
        for row_no, row in enumerate(rows, start=2)
    ]

    groups: dict[str, list[tuple[int, dict]]] = {}
    for row_no, data in parsed:
        exam_set_id = data.get("exam_set_id")
        if exam_set_id:
            groups.setdefault(exam_set_id, []).append((row_no, data))

    col = _COLUMNS["workflow_status"]
    updates = []
    for members in groups.values():
        if len(members) < 2:
            continue
        for row_no, data in members:
            if data.get("workflow_status") or _is_used(data):
                continue
            others_used = any(
                _is_used(other_data)
                for other_row_no, other_data in members
                if other_row_no != row_no
            )
            if not others_used:
                continue
            updates.append({
                "range": f"{SHEET_TAB}!{col}{row_no}",
                "values": [["paper"]],
                "_preview": data.get("name") or data.get("exam_id") or f"row {row_no}",
            })
    return updates


def parse_args(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--apply",
        action="store_true",
        help="실제 Google Sheet에 변경을 적용합니다. 생략하면 Dry-run입니다.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    repo = SheetsExamSetRepository()
    rows = repo._read_all_rows()
    updates = build_workflow_status_updates(rows)

    if not updates:
        print("백필할 행이 없습니다 (조건에 맞는 방치된 시험지 원본이 없음).")
        return

    print(f"대상 Spreadsheet ID: {repo._spreadsheet_id}")
    print(f"workflow_status=paper 백필 대상: {len(updates)}개 행")
    for update in updates:
        print(f"  - {update['range']}: {update['_preview']}")

    if not args.apply:
        print("Dry-run 완료: 실제 변경은 적용하지 않았습니다. 적용하려면 --apply를 사용하세요.")
        return

    body_data = [
        {"range": update["range"], "values": update["values"]}
        for update in updates
    ]
    repo._values().batchUpdate(
        spreadsheetId=repo._spreadsheet_id,
        body={"valueInputOption": "RAW", "data": body_data},
    ).execute()
    print(f"{len(updates)}개 행에 workflow_status=paper를 백필했습니다.")


if __name__ == "__main__":
    main()
