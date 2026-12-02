"""SNS 게시물 성과 데이터 정제기.

사용: python clean.py [입력.xlsx ...] [--year 2026]   (인자 없으면 파일 선택 창)
exe: 파일을 exe 위에 드래그하거나, 더블클릭 후 파일 선택. 결과는 원본 옆 '원본명_정제.xlsx'.
원칙: 완전 중복만 삭제하고, 나머지 문제 행은 지우지 않고 issue 컬럼에 사유를 남긴다.
"""
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

NUM_COLS = ["impressions", "reach", "likes", "comments", "saves", "shares", "clicks"]
CHANNELS = {"instagram": "instagram", "insta": "instagram", "ig": "instagram",
            "tiktok": "tiktok", "tt": "tiktok"}
FORMATS = {"릴스": "릴스", "reels": "릴스", "reel": "릴스", "카드뉴스": "카드뉴스",
           "단일이미지": "단일 이미지", "이미지": "단일 이미지", "라이브": "라이브", "live": "라이브"}
THUMBS = {"제품": "제품", "product": "제품", "인물": "인물", "person": "인물", "model": "인물"}


def parse_date(v, year):
    """datetime / 엑셀 일련번호 / '2026.1.2' '2026-01-02' '2026/1/2' '1월 2일' '2026년 1월 2일' → Timestamp."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return pd.NaT
    if isinstance(v, (datetime, pd.Timestamp)):
        return pd.Timestamp(v).normalize()
    if isinstance(v, (int, float)) and 20000 < v < 80000:  # 엑셀 일련번호
        return pd.Timestamp(datetime(1899, 12, 30) + timedelta(days=int(v)))
    s = str(v).strip()
    m = re.fullmatch(r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?\.?", s)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})\s*[월.\-/]\s*(\d{1,2})\s*일?", s)
        if not m:
            return pd.NaT
        y, (mo, d) = year, map(int, m.groups())
    try:
        return pd.Timestamp(y, mo, d)
    except ValueError:  # 2월 30일 같은 없는 날짜
        return pd.NaT


def parse_num(v):
    """1234 / '1,234' / ' 1234회 ' / '１２３４' → float, 해석 불가·음수 → NaN."""
    if v is None or isinstance(v, bool):
        return np.nan
    if isinstance(v, (int, float)):
        return float(v) if v >= 0 else np.nan
    s = str(v).strip().translate({ord(c): ord(c) - 0xFEE0 for c in "０１２３４５６７８９"})
    s = re.sub(r"[,\s회건개]", "", s)
    try:
        f = float(s)
    except ValueError:
        return np.nan
    return f if f >= 0 else np.nan


def norm_label(v, mapping):
    key = re.sub(r"[\s_\-]", "", str(v)).lower() if v is not None else ""
    return mapping.get(key, np.nan)


def clean(raw, year=2026):
    log = []
    d = raw.copy()
    d.columns = [str(c).strip().lower() for c in d.columns]
    n0 = len(d)
    d = d.drop_duplicates()
    log.append(("완전 중복 행 삭제", n0 - len(d)))

    issues = pd.Series([[] for _ in range(len(d))], index=d.index)

    def flag(mask, why):
        for i in d.index[mask]:
            issues[i].append(why)
        log.append((why, int(mask.sum())))

    d["post_id"] = d["post_id"].astype(str).str.strip().str.upper()
    d["posted_at"] = d["posted_at"].map(lambda v: parse_date(v, year))
    flag(d["posted_at"].isna(), "날짜 해석 불가")

    for col, mp in [("channel", CHANNELS), ("format", FORMATS), ("thumb_type", THUMBS)]:
        before = d[col].astype(str)
        d[col] = d[col].map(lambda v: norm_label(v, mp))
        log.append((f"{col} 표기 통일(값 변경)", int(((before != d[col].astype(str)) & d[col].notna()).sum())))
        flag(d[col].isna(), f"{col} 미확인 값")

    for c in NUM_COLS:
        was_text = d[c].map(lambda v: isinstance(v, str))
        d[c] = d[c].map(parse_num)
        log.append((f"{c} 텍스트→숫자 변환", int(was_text.sum())))
    flag(d["clicks"].isna(), "clicks 결측")
    flag(d[[c for c in NUM_COLS if c != "clicks"]].isna().any(axis=1), "지표 결측/음수")
    flag(d["reach"] > d["impressions"], "도달>노출 (논리 오류)")

    dup_id = d["post_id"].duplicated(keep=False)
    flag(dup_id, "post_id 중복(내용 다름)")

    # 채널×형식별 노출 상위 1%를 바이럴로 표시: 중앙값 분석엔 남기고 평균 분석 시 참고
    p99 = d.groupby(["channel", "format"])["impressions"].transform(lambda s: s.quantile(0.99))
    d["is_viral"] = d["impressions"] > p99
    log.append(("바이럴(채널×형식 노출 상위1%) 표시", int(d["is_viral"].sum())))

    d["issue"] = issues.map(lambda x: ", ".join(x))
    d["use_for_analysis"] = d["issue"].eq("") | d["issue"].eq("clicks 결측")
    d["ctr_%"] = d["clicks"] / d["impressions"] * 100
    d["engagement_%"] = d[["likes", "comments", "saves", "shares"]].sum(axis=1) / d["reach"] * 100
    d["save_%"] = d["saves"] / d["reach"] * 100
    d["share_%"] = d["shares"] / d["reach"] * 100
    d["month"] = d["posted_at"].dt.month
    d["weekday"] = d["posted_at"].dt.day_of_week.map(dict(enumerate("월화수목금토일")))
    for c in NUM_COLS[:-1]:
        d[c] = d[c].astype("Int64")
    d["clicks"] = d["clicks"].astype("Int64")
    d = d.sort_values(["posted_at", "post_id"]).reset_index(drop=True)
    return d, pd.DataFrame(log, columns=["처리 항목", "건수"])


def summaries(d):
    ok = d[d["use_for_analysis"]]
    agg = dict(게시물수=("post_id", "size"), 노출_중앙값=("impressions", "median"),
               클릭_중앙값=("clicks", "median"), CTR_중앙값=("ctr_%", "median"),
               참여율_중앙값=("engagement_%", "median"), 저장률_중앙값=("save_%", "median"),
               공유율_중앙값=("share_%", "median"))
    by_kind = ok.groupby(["channel", "format", "thumb_type"]).agg(**agg).reset_index()
    by_month = ok.groupby(["month", "channel"]).agg(**agg).reset_index()
    by_month_thumb = ok.groupby(["month", "thumb_type"]).agg(**agg).reset_index()
    return by_kind, by_month, by_month_thumb


def write(d, log, path):
    by_kind, by_month, by_month_thumb = summaries(d)
    sheets = {
        "날짜순": d,
        "종류순": d.sort_values(["channel", "format", "thumb_type", "posted_at"]),
        "종류별_요약": by_kind,
        "월별_채널_요약": by_month,
        "월별_썸네일_요약": by_month_thumb,
        "문제행": d[d["issue"] != ""],
        "정제로그": log,
    }
    with pd.ExcelWriter(path, engine="openpyxl", date_format="yyyy-mm-dd") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
            ws = xw.sheets[name]
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for col in ws.iter_cols(min_row=1, max_row=1):
                h = str(col[0].value)
                ws.column_dimensions[col[0].column_letter].width = max(10, min(28, len(h) * 2))
                fmt = ("yyyy-mm-dd" if h == "posted_at" else "0.00" if ("%" in h or "률" in h or "율" in h or "CTR" in h)
                       else "#,##0" if h in NUM_COLS or "중앙값" in h or h == "게시물수" else None)
                if fmt:
                    for cell in ws[col[0].column_letter][1:]:
                        cell.number_format = fmt


def out_path(src):
    """원본 옆에 '원본파일명_정제.xlsx'. 원본과 같은 경로가 되는 일은 없게 한다."""
    p = Path(src)
    dst = p.with_name(f"{p.stem}_정제.xlsx")
    assert dst.resolve() != p.resolve()
    return dst


def run(src, year):
    src = Path(src)
    # dtype=object: 텍스트로 들어온 값도 그대로 받아 직접 해석. 원본은 읽기만 한다.
    raw = (pd.read_csv(src, dtype=object, encoding="utf-8-sig") if src.suffix.lower() == ".csv"
           else pd.read_excel(src, dtype=object))
    out, log = clean(raw, year)
    dst = out_path(src)
    write(out, log, dst)
    print(log.to_string(index=False))
    print(f"\n{len(raw)}행 → {len(out)}행, 분석 사용 {int(out['use_for_analysis'].sum())}행\n저장: {dst}")


def pick_files():
    from tkinter import Tk, filedialog
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    files = filedialog.askopenfilenames(title="정제할 파일 선택",
                                        filetypes=[("엑셀/CSV", "*.xlsx *.csv"), ("모든 파일", "*.*")])
    root.destroy()
    return list(files)


if __name__ == "__main__":
    year = int(sys.argv[sys.argv.index("--year") + 1]) if "--year" in sys.argv else 2026
    # 드래그 앤 드롭하면 파일 경로가 인자로 들어오고, 없으면 파일 선택 창을 연다
    files = [a for a in sys.argv[1:] if not a.startswith("--") and a != str(year)] or pick_files()
    if not files:
        print("선택한 파일이 없습니다.")
    failed = 0
    for f in files:
        print(f"\n=== {f}")
        try:
            run(f, year)
        except Exception as e:  # 한 파일이 실패해도 나머지는 계속 처리
            failed += 1
            print(f"실패: {type(e).__name__}: {e}")
    if getattr(sys, "frozen", False):  # exe로 실행하면 창이 바로 닫히지 않게
        input("\n엔터를 누르면 닫힙니다...")
    sys.exit(1 if failed else 0)
