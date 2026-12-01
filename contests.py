"""링커리어에서 접수 중인 학부생 공모전을 모아 정적 페이지용으로 저장한다."""

import json
import re
import time
from datetime import datetime
from pathlib import Path

from jobs import KST, LK_API, LK_HEADERS, ms_to_date, request, warn

OUT = Path(__file__).parent / "docs" / "contests.json"
PAGE_SIZE = 100
ACTIVITY_TYPE = "3"  # 링커리어 공모전
ELIGIBLE_TARGETS = {"대학생", "대상 제한 없음"}
NON_ENTRY_TITLE = re.compile(r"^\s*\[\s*(?:(?:무료|사전)\s*)?관람(?:\s*안내)?\s*\]")
QUERY = """
query($f:ActivityFilter,$o:ActivityOrder,$p:Pagination) {
  activities(filterBy:$f,orderBy:$o,pagination:$p) {
    totalCount
    nodes {
      id title organizationName recruitStartAt recruitCloseAt
      categories { name }
      targets { name }
    }
  }
}
"""


def contest_nodes():
    page = 1
    while True:
        variables = {
            "f": {"activityTypeID": ACTIVITY_TYPE, "status": "OPEN"},
            "o": {"direction": "DESC", "field": "CREATED_AT"},
            "p": {"page": page, "pageSize": PAGE_SIZE},
        }
        response = json.loads(request(LK_API, {"query": QUERY, "variables": variables}, LK_HEADERS))
        if response.get("errors"):
            raise RuntimeError(response["errors"][0]["message"])
        listing = response["data"]["activities"]
        nodes = listing["nodes"]
        if not nodes and (page - 1) * PAGE_SIZE < listing["totalCount"]:
            raise RuntimeError(f"공모전 목록 {page}쪽을 가져오지 못했습니다")
        yield from nodes
        if page * PAGE_SIZE >= listing["totalCount"]:
            return
        page += 1
        time.sleep(0.5)


def collect(now):
    now_ms = int(now.timestamp() * 1000)
    items = {}
    for node in contest_nodes():
        targets = [target["name"] for target in node["targets"] or []]
        if ELIGIBLE_TARGETS.isdisjoint(targets):
            continue

        activity_id = node["id"]
        title = (node["title"] or "").strip()
        start_at = node["recruitStartAt"]
        close_at = node["recruitCloseAt"]
        if not title or NON_ENTRY_TITLE.match(title):
            continue
        if (start_at and start_at > now_ms) or (close_at and close_at <= now_ms):
            continue

        items[activity_id] = {
            "id": activity_id,
            "title": title,
            "organizer": node["organizationName"] or "",
            "url": f"https://linkareer.com/activity/{activity_id}",
            "categories": [category["name"] for category in node["categories"] or []],
            "targets": targets,
            "deadline": ms_to_date(close_at),
            "close_at": close_at,
        }
    return sorted(items.values(), key=lambda item: item["close_at"] or float("inf"))


def main():
    now = datetime.now(KST)
    try:
        items = collect(now)
        data = {"updated": now.strftime("%Y-%m-%d %H:%M"), "source_ok": True, "items": items}
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        warn(f"링커리어 공모전: {exc}")
        data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"updated": None, "items": []}
        data["source_ok"] = False

    print(f'공모전: {len(data["items"])}개' + ("" if data["source_ok"] else " (이전 데이터 유지)"))
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    OUT.with_suffix(".js").write_text(
        "window.CONTESTS = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
