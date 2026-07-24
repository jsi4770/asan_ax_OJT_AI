"""
exam_sets 시트의 기존 행 중, 같은 시험지에서 실제로 회차가 파생된 게 확인되는 그룹에
workflow_status(paper/exam_round)를 소급 기록한다.

배경: admin_service.create_exam_set()/create_exam_round_from_paper()는 이제 새로 만드는
행마다 workflow_status를 기록하고, list_exam_sets()는 같은 exam_set_id에 workflow_status
="exam_round"인 행이 하나라도 있으면 그 그룹의 "paper" 행을 시험 생성관리·응시 현황 목록에서
제외한다(CLAUDE.md "시험지 원본(workflow_status=paper)은 시험 관리·응시 현황 목록에서 항상
제외할 것" 참고. 단, 회차를 한 번도 만든 적 없는 원본은 계속 노출해 "일정 미정"으로 보이게
둔다). 이 필드가 생기기 전에 이미 만들어진 행에는 workflow_status가 없어 하위 호환으로 계속
노출되므로, 관리자가 예전에 만든 시험지에서 회차를 뽑아 일정·배정을 마쳤어도 원본 행은
"일정 미정"에 영구히 남는다.

이 스크립트는 같은 exam_set_id를 가진 행이 둘 이상이고, 그중 최소 하나는 실제로 쓰인 적
있고(exam_datetime 또는 assigned_users가 채워짐) 최소 하나는 비어있는(미사용) 그룹에서만
동작한다(보수적 판단).

- 미사용 행 → workflow_status="paper"
- 사용된 행 → workflow_status="exam_round" (list_exam_sets()가 "같은 exam_set_id에 회차가
  있다"고 판단하려면 이 표시가 필요하다 — 안 하면 미사용 행을 paper로 표시해도 그룹에
  exam_round 표시가 하나도 없어서 필터가 걸리지 않는다)

exam_set_id가 단독(그룹에 한 행뿐)이거나, 그룹 전체가 미사용이거나 전체가 사용 중이면
건드리지 않는다 — 회차 개념이 생기기 전 방식으로 만든 단독 시험이거나 판단 근거가 없는
경우라, 잘못 표시하면 실제 시험이 화면에서 사라진다. 이미 workflow_status가 채워진 행(이
스크립트를 다시 돌리거나, 수정 이후 새로 만든 행)도 건드리지 않는다.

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
        used_members = [(row_no, data) for row_no, data in members if _is_used(data)]
        unused_members = [(row_no, data) for row_no, data in members if not _is_used(data)]
        if not used_members or not unused_members:
            continue
        for row_no, data in unused_members:
            if data.get("workflow_status"):
                continue
            updates.append({
                "range": f"{SHEET_TAB}!{col}{row_no}",
                "values": [["paper"]],
                "_preview": f"paper ← {data.get('name') or data.get('exam_id') or f'row {row_no}'}",
            })
        for row_no, data in used_members:
            if data.get("workflow_status"):
                continue
            updates.append({
                "range": f"{SHEET_TAB}!{col}{row_no}",
                "values": [["exam_round"]],
                "_preview": f"exam_round ← {data.get('name') or data.get('exam_id') or f'row {row_no}'}",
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
        print("백필할 행이 없습니다 (조건에 맞는 시험지 원본·회차 그룹이 없음).")
        return

    print(f"대상 Spreadsheet ID: {repo._spreadsheet_id}")
    print(f"workflow_status 백필 대상: {len(updates)}개 행")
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
    print(f"{len(updates)}개 행에 workflow_status를 백필했습니다.")


if __name__ == "__main__":
    main()
