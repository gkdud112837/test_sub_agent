"""python test_clean.py — 지저분한 입력 샘플로 정제 규칙 확인."""
from datetime import datetime

import pandas as pd

from clean import clean, out_path, parse_date, parse_num

assert out_path(r"C:\data\posts_raw.xlsx").name == "posts_raw_정제.xlsx"
assert out_path("a.csv").name == "a_정제.xlsx"

T = pd.Timestamp
assert parse_date("2026.1.2", 2026) == T(2026, 1, 2)
assert parse_date("2026-01-02", 2026) == T(2026, 1, 2)
assert parse_date("2026년 1월 2일", 2026) == T(2026, 1, 2)
assert parse_date("1월 2일", 2026) == T(2026, 1, 2)
assert parse_date(46024, 2026) == T(2026, 1, 2)
assert parse_date(datetime(2026, 1, 2, 13, 5), 2026) == T(2026, 1, 2)
assert pd.isna(parse_date("2월 30일", 2026)) and pd.isna(parse_date("어제", 2026))
assert parse_num("1,234") == 1234 and parse_num(" 12회 ") == 12 and parse_num("１２") == 12
assert pd.isna(parse_num("-5")) and pd.isna(parse_num("abc")) and pd.isna(parse_num(None))

row = dict(post_id="p1", posted_at="2026.1.2", channel="Instagram", format="릴스", thumb_type="인물",
           impressions="1,000", reach=800, likes=10, comments=1, saves=2, shares=3, clicks=20)
raw = pd.DataFrame([row, row,  # 완전 중복
                    {**row, "post_id": "P2", "channel": "in_stagram", "reach": 2000},  # 도달>노출
                    {**row, "post_id": "P3", "channel": "youtube", "clicks": None}])
out, log = clean(raw)
assert len(out) == 3
assert out.loc[out.post_id == "P1", "channel"].item() == "instagram"
assert out.loc[out.post_id == "P1", "impressions"].item() == 1000
assert "도달>노출" in out.loc[out.post_id == "P2", "issue"].item()
assert "channel 미확인 값" in out.loc[out.post_id == "P3", "issue"].item()
assert not out.loc[out.post_id == "P3", "use_for_analysis"].item()
print("ok")
