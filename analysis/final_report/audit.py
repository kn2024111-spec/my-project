"""정본 전수 대조(Self-Audit): analysis/FINAL_REPORT.md 의 모든 수치·날짜·인용·참고문헌·파일 경로를 정본과 1:1 대조한다.

정본(Single Source of Truth)
- analysis/REPORT.md, analysis/tables/*.csv
- data/processed/processing_summary.json, data/collection_log.json, data/population.csv
- review/REPORT.md, review/output/flow.json, review/output/audit.json,
  review/output/included_library.json(서지: 제목·저자·연도·학술지·DOI만 사용, 초록 속 숫자는 정본 수치로 쓰지 않음)
- pipeline/*.py, pipeline/README.md (수집·검증 절차의 설정값)

검사 항목
1. 수치: 본문의 모든 숫자를 값 단위로 정본 숫자 집합과 대조(쉼표 제거, CSV 값은 소수 0~2자리 반올림값 포함)
2. 날짜: YYYY-MM-DD, YYYY-MM 형식은 정본 텍스트에 같은 문자열이 있어야 함
3. 인용: 본문 인용 표기(저자(연도))가 98건 라이브러리의 논문 1건과 대응해야 함
4. 참고문헌: 목록의 각 줄이 라이브러리의 저자·연도·제목·학술지·DOI와 글자 단위로 일치해야 함
5. 경로: 본문에 적힌 저장소 파일·폴더 경로가 실제로 존재해야 함
수치가 아닌 '구조 번호'(장·절 번호, 표·그림 번호, 대안 번호, 이론 용어 속 숫자 등)는 아래 STRUCTURAL 규칙으로만 제외하고,
제외한 항목은 모두 audit_report.json 에 기록한다. 검증 로그 구역(AUDIT_LOG) 자체는 대조 대상에서 뺀다.

실행: python analysis/final_report/audit.py   (불일치가 있으면 종료 코드 1)
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
REPORT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "analysis" / "FINAL_REPORT.md"
# 이 빌드가 대조 뒤에 만드는 산출물(대조 시점에는 아직 없음)
GENERATED = {"analysis/FINAL_REPORT.docx", "analysis/final_report/audit_report.json"}
LIB = ROOT / "review" / "output" / "included_library.json"
TAB = ROOT / "analysis" / "tables"

CANON_TEXT = [
    "analysis/REPORT.md", "review/REPORT.md", "review/output/flow.json", "review/output/audit.json",
    "data/processed/processing_summary.json", "data/collection_log.json", "data/population.csv",
    "pipeline/README.md", "pipeline/api.py", "pipeline/collect.py", "pipeline/process.py",
    "pipeline/analyze.py", "pipeline/collect_population.py", "pipeline/run_all.py",
]
CANON_CSV = sorted((ROOT / "analysis" / "tables").glob("*.csv"))

# 수치가 아닌 구조 번호·고유명사 속 숫자 (범주, 정규식)
STRUCTURAL = [
    ("장 번호", r"제\d+장"),
    ("표·그림 번호", r"(?:<표|\[그림|표|그림) \d+-\d+"),
    ("대안 번호", r"대안 \d"),
    ("반론 번호", r"반론 \d"),
    ("이론 용어", r"제3종 오류|6가지 결정 기준|6가지|세 가지"),
    ("델파이 조사 차수", r"[123]차 조사"),
    ("수식 기호", r"t = 0, 1, …, T|\(1 \+ r\)\^t"),
    ("고유명사", r"코로나19|PRISMA 2020|Capacity for Care|B/C"),
    ("목록·제목 번호", r"(?m)^\s*(?:#+\s*|-\s+)?\d+\\?\.\s"),
    ("원 숫자 목록", r"[①②③④⑤⑥⑦]"),
]
NUM_RE = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)?")
DATE_RE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b")
CITE_RE = re.compile(r"([A-Za-z가-힣À-ž]+(?: 외)?\((?:19|20)\d{2}\))")


def dec(s: str) -> Decimal:
    return Decimal(s.replace(",", "")).normalize()


def canon_numbers():
    texts, nums = [], set()
    for rel in CANON_TEXT:
        t = (ROOT / rel).read_text(encoding="utf-8")
        texts.append(t)
        nums |= {dec(n) for n in NUM_RE.findall(t)}
    for f in CANON_CSV:
        t = f.read_text(encoding="utf-8-sig")
        if f.stem == "10_occupancy_est":
            # 일별 730여 행을 통째로 넣으면 아무 날짜·두수나 '정본'이 되므로 요약값만 정본으로 쓴다
            occ = pd.read_csv(f, encoding="utf-8-sig")
            v = occ.iloc[:, 1]
            texts.append(f"{occ.iloc[0, 0]} {occ.iloc[-1, 0]} {occ.iloc[v.idxmax(), 0]}")
            nums |= {Decimal(round(v.mean())), Decimal(int(v.min())), Decimal(int(v.max()))}
            continue
        texts.append(t)
        for row in csv.reader(t.splitlines()):
            for cell in row:
                for n in NUM_RE.findall(cell):
                    v = Decimal(n.replace(",", ""))
                    nums.add(v.normalize())
                    for q in ("1", "0.1", "0.01"):
                        nums.add(v.quantize(Decimal(q), rounding=ROUND_HALF_UP).normalize())
    # 서지(초록 제외): 연도·제목
    lib = json.loads(LIB.read_text(encoding="utf-8"))
    for p in lib:
        texts.append(f"{p['title']} {p['year']}")
        nums.add(Decimal(p["year"]))
    nums.add(Decimal(len(lib)))
    return "\n".join(texts), nums, lib


def key_facts():
    """핵심 주장 맥락 대조: 정본 파일에서 값을 다시 계산해, 보고서에 '그 값이 그 맥락에서' 나오는지 확인한다.
    (예: '개 6,488건(69.1%)'처럼 대상과 값이 함께 있어야 함. 값이 정본 어딘가에 있다는 것만으로는 통과하지 않음)"""
    rd = lambda n: pd.read_csv(TAB / f"{n}.csv", encoding="utf-8-sig")
    c = lambda v: f"{int(round(float(v))):,}"
    r1 = lambda v: f"{Decimal(str(v)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}"
    E = re.escape
    F = []
    summ = json.loads((ROOT / "data/processed/processing_summary.json").read_text(encoding="utf-8"))
    log = json.loads((ROOT / "data/collection_log.json").read_text(encoding="utf-8"))["months"]
    fetched = sum(v["fetched"] for v in log.values())
    gaps = {k: v["sourceGap"] for k, v in log.items() if v.get("sourceGap")}
    F += [("수집=정제=분석 건수", E(f"{c(fetched)} = {c(summ['raw_rows'])} = {c(summ['clean_rows'])}")),
          ("수집 개월(완료/전체)", E(f"{sum(v['complete'] for v in log.values())} / {len(log)}")),
          ("형식 오류 제외 건수(표 3-2)", E(f"| 형식 오류로 제외 | {summ['rejected']} |")),
          ("중복 제거 건수(표 3-2)", E(f"| 중복 제거 | {summ['duplicates_removed']} |")),
          ("원천 누락 비율", E(f"전체의 {100 * sum(gaps.values()) / (fetched + sum(gaps.values())):.2f}%"))]
    F += [(f"원천 누락 {k}", E(f"{k} {v}건")) for k, v in gaps.items()]
    lg = {"2021-05": (135, 134), "2023-02": (104, 103)}
    for k, (tot, got) in lg.items():
        assert (log[k]["totalCount"], log[k]["fetched"]) == (tot, got)
        F.append((f"{k} 총건수·수집", f"총건수 {tot}건에 수집 {got}건"))
    y = rd("01_yearly")
    for _, r in y.iterrows():
        yr = int(r["연도"])
        if r["집계 일수"] < 365:
            F.append((f"{yr} 부분 연도", E(f"{int(r['집계 일수'])}일 동안 {c(r['구조 건수'])}건")))
        else:
            F.append((f"{yr} 구조 건수", rf"{yr}년\S{{0,3}}\s?\(?{E(c(r['구조 건수']))}건"))
    for yr in (2019, 2025):
        r = y[y["연도"] == yr].iloc[0]
        F.append((f"{yr} 인구", E(f"{yr}년 {c(r['인구'])}명")))
        F.append((f"{yr} 인구 1천명당", E(f"{yr}년 {r['인구 1천명당']:.2f}건")))
    last3 = y[y["연도"].between(2023, 2025)]
    F.append(("최근 3년 일평균", E(f"일평균은 {r1(last3['구조 건수'].sum() / last3['집계 일수'].sum())}건")))
    m = rd("02_monthly_avg").set_index("월").iloc[:, 0]
    F.append(("월평균 최대·최소 배율", E(f"약 {r1(m.max() / m.min())}배")))
    for mo in (int(m.idxmax()), int(m.idxmin()), 5, 6, 8, 9, 10):
        F.append((f"{mo}월 평균", E(f"{mo}월({r1(m[mo])}건)")))
    w = rd("03_weekday").set_index("요일")
    for d, name in (("월", "월요일이"), ("토", "토요일"), ("일", "일요일")):
        F.append((f"{d}요일", E(f"{name} {c(w.loc[d, '건수'])}건({r1(w.loc[d, '비율(%)'])}%)")))
    F.append(("주말 비율", E(f"전체의 {r1(100 * (w.loc['토', '건수'] + w.loc['일', '건수']) / w['건수'].sum())}%")))
    sp = rd("04_species_by_year").set_index("year")
    tot = sp.sum()
    for k in ("개", "고양이", "기타"):
        F.append((f"{k} 구성", E(f"{k} {c(tot[k])}건({r1(100 * tot[k] / tot.sum())}%)")))
    F.append(("개 연도 변화", E(f"개는 2019년 {c(sp.loc[2019, '개'])}건에서 2025년 {c(sp.loc[2025, '개'])}건")))
    F.append(("고양이 연도 변화", E(f"고양이는 2019년 {c(sp.loc[2019, '고양이'])}건에서 2023년 {c(sp.loc[2023, '고양이'])}건으로 늘었다가 2025년 {c(sp.loc[2025, '고양이'])}건")))
    ag = rd("05_age_by_species").set_index("species")
    F.append(("개 나이", E(f"개는 1세 미만이 {c(ag.loc['개', '1세 미만'])}건, 3~7세가 {c(ag.loc['개', '3~7세'])}건")))
    F.append(("개 1세 미만 비율", E(f"개의 {r1(100 * ag.loc['개', '1세 미만'] / ag.loc['개'].sum())}%가 1세 미만")))
    F.append(("고양이 1세 미만", E(f"1세 미만이 {c(ag.loc['고양이', '1세 미만'])}건으로 고양이의 {r1(100 * ag.loc['고양이', '1세 미만'] / ag.loc['고양이'].sum())}%")))
    F.append(("개 8세 이상", E(f"8세 이상도 {c(ag.loc['개', '8세 이상'])}건")))
    df = pd.read_csv(ROOT / "data/processed/cheonan_rescues.csv", encoding="utf-8-sig")
    nt = df[df["neutered"] != "미상"]
    F.append(("중성화", E(f"기록된 {c(len(nt))}건 가운데 중성화된 동물은 {r1(100 * (nt['neutered'] == '예').mean())}%")))
    end = df[(df["year"] <= 2025) & (df["outcome"] != "보호중")]
    vc = end["outcome"].value_counts(normalize=True) * 100
    F.append(("완결 연도 종료 건", E(f"종료 건 {c(len(end))}건")))
    F.append(("완결 연도 처리 결과", E(", ".join(f"{k} {r1(v)}%" for k, v in vc.items()))))
    for k, keys in (("개", ("반환", "입양", "자연사", "안락사")), ("고양이", ("반환", "입양", "자연사", "안락사"))):
        v = end[end["species"] == k]["outcome"].value_counts(normalize=True) * 100
        F.append((f"{k} 처리 결과", E(f"{k}는 " + ", ".join(f"{o} {r1(v[o])}%" for o in keys))))
    sh = rd("06_outcome_share_by_year").set_index("year")
    e = sh["안락사"]
    F.append(("연도별 안락사 비율", E(f"안락사 비율은 2019년 {r1(e[2019])}%, 2020년 {r1(e[2020])}%로 낮았다가 2021년 {r1(e[2021])}%, 2022년 {r1(e[2022])}%로 높아졌고, 2023년 {r1(e[2023])}%, 2024년 {r1(e[2024])}%, 2025년 {r1(e[2025])}%")))
    F.append(("입양 비율 변화", E(f"입양 비율은 2020년 {r1(sh.loc[2020, '입양'])}%에서 2023년 {r1(sh.loc[2023, '입양'])}%")))
    cnt = rd("06_outcome_count_by_year").set_index("year")
    F.append(("2023 자연사", E(f"2023년 {r1(sh.loc[2023, '자연사'])}%({c(cnt.loc[2023, '자연사'])}건)")))
    F.append(("2025 반환", E(f"반환 비율은 2025년 {r1(sh.loc[2025, '반환'])}%")))
    F.append(("2026 보호중", E(f"보호중인 건({r1(sh.loc[2026, '보호중'])}%)")))
    F.append(("2026 안락사", E(f"2026년 안락사 비율 {r1(sh.loc[2026, '안락사'])}%")))
    dd = rd("07_days_to_outcome_est").set_index("outcome")
    for o in ("반환", "입양", "자연사", "안락사", "기증"):
        josa = "은" if (ord(o[-1]) - 0xAC00) % 28 else "는"  # 받침 있으면 '은'

        F.append((f"{o} 소요일", rf"{o}{josa} {E(c(dd.loc[o, 'count']))}건\S*\s중앙값이? {int(dd.loc[o, '50%'])}일"))
    F.append(("안락사 하위 25%", E(f"하위 25%가 {int(dd.loc['안락사', '25%'])}일")))
    F.append(("입양 상위 25%", E(f"상위 25%가 {int(dd.loc['입양', '75%'])}일")))
    gu = rd("08_gu").set_index("구")["건수"]
    for k in gu.index:
        F.append((f"{k} 건수", rf"{E(k)}'?이? {E(c(gu[k]))}건\({r1(100 * gu[k] / gu.sum())}%\)"))
    dong = rd("09_dong_top15")
    for _, r in dong.head(5).iterrows():
        F.append((f"{r.iloc[0]} 순위", E(f"{r.iloc[0]}({c(r.iloc[1])}건)")))
    occ = rd("10_occupancy_est"); v = occ.iloc[:, 1]
    F.append(("구 미상 비율", E(f"'미상'인 건이 {r1(100 * gu['미상'] / gu.sum())}%")))
    rec = y[y["연도"].between(2024, 2026)]["일평균"]
    F.append(("최근 세 해 일평균", E("일평균(" + ", ".join(f"{r1(v)}건" for v in rec) + ")")))
    F.append(("보호 두수 요약", E(f"평균 {round(v.mean())}마리, 최소 {int(v.min())}마리, 최대 {int(v.max())}마리({occ.iloc[v.idxmax(), 0]})")))
    lib = json.loads(LIB.read_text(encoding="utf-8"))
    F.append(("선행연구 건수", E(f"국내외 논문 {len(lib)}건")))
    tags = {}
    for p in lib:
        for t in p["tags"]:
            if t != "검증완료":
                tags[t] = tags.get(t, 0) + 1
    for t, n in tags.items():
        name, _, cl = t.partition("(")
        F.append((f"범주 {name}", rf"{E(name)} \({E(cl)} \| {n} \|"))
    return F


# 압축 과정에서 본문에서 빠질 수 있는 세부 주장: 주어(앵커)가 보고서에 있을 때만 값까지 대조한다.
# 앵커가 있는데 값이 다르면 불일치로 잡히므로, 빠진 주장이 틀린 값으로 되살아나는 경우도 검출된다.
OPTIONAL = {
    **{f"{m}월 평균": f"{m}월(" for m in (5, 6, 8, 9, 10)},
    "토요일": "토요일 ", "일요일": "일요일 ",
    "개 연도 변화": "개는 2019년", "고양이 연도 변화": "고양이는 2019년",
    "개 나이": "개는 1세 미만이", "개 8세 이상": "8세 이상도", "고양이 1세 미만": "건으로 고양이의",
    "미상 건수": "미상'이", "서북구 건수": "서북구 ", "동남구 건수": "동남구 ",
    "성정동 순위": "성정동(", "성거읍 순위": "성거읍(", "기증 소요일": "기증은",
}


def strip_sections(text):
    text = re.sub(r"<!-- AUDIT_LOG_START -->.*?<!-- AUDIT_LOG_END -->", "", text, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    body, _, refs = text.partition("## 참고문헌")
    refs, _, after = refs.partition("### 정본 자료")
    return body + "\n" + after, refs


def main():
    canon_text, canon_nums, lib = canon_numbers()
    raw = REPORT.read_text(encoding="utf-8")
    body, refs = strip_sections(raw)
    fails, structural, checked = [], {}, []

    # 5. 경로 (코드 표기 안의 저장소 경로)
    paths = sorted(set(re.findall(r"`([\w./*-]+/[\w./*-]*|[\w-]+\.(?:py|md|csv|json))`", body)))
    for p in paths:
        if p in GENERATED:
            continue
        cands = list(ROOT.glob(p)) or list(ROOT.glob(f"**/{p}"))
        if not cands:
            fails.append({"type": "경로", "value": p, "reason": "저장소에 없음"})
    body = re.sub(r"`[^`]*`", " ", body)                 # 코드 표기(경로·변수명)는 수치 대조에서 제외
    body = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", body)     # 그림 파일 링크

    # 3. 인용 (본문)
    cites = CITE_RE.findall(body)
    cmap = json.loads((HERE / "citations.json").read_text(encoding="utf-8"))
    for c in cites:
        if c not in cmap:
            fails.append({"type": "인용", "value": c, "reason": "98건 라이브러리 대응 없음"})
            continue
        e = cmap[c]
        if not any(p["title"] == e["title"] and p["year"] == e["year"] and p["url"] == e["url"] for p in lib):
            fails.append({"type": "인용", "value": c, "reason": "라이브러리 서지와 불일치"})
    body = CITE_RE.sub(" ", body)

    # 4. 참고문헌 목록
    ref_lines = [l for l in refs.splitlines() if l.startswith("- ")]
    lib_lines = {f"- {', '.join(p['authors'])} ({p['year']}). {p['title']}. *{p['venue']}*. {p['url']}" for p in lib}
    for l in ref_lines:
        if l not in lib_lines:
            fails.append({"type": "참고문헌", "value": l[:120], "reason": "라이브러리와 글자 단위 불일치"})

    # 2. 날짜
    for d in DATE_RE.findall(body):
        checked.append(("날짜", d))
        if d not in canon_text:
            fails.append({"type": "날짜", "value": d, "reason": "정본에 같은 날짜 없음"})
    body = DATE_RE.sub(" ", body)

    # 구조 번호 제외(기록)
    for cat, pat in STRUCTURAL:
        hits = re.findall(pat, body)
        if hits:
            structural[cat] = structural.get(cat, 0) + len(hits)
        body = re.sub(pat, " ", body)

    # 1. 수치
    for line_no, line in enumerate(body.splitlines(), 1):
        for n in NUM_RE.findall(line):
            checked.append(("수치", n))
            if dec(n) not in canon_nums:
                fails.append({"type": "수치", "value": n, "context": line.strip()[:160], "reason": "정본에 없는 수치"})

    # 6. 핵심 주장 맥락 대조
    facts = key_facts()
    skipped = []
    for label, pat in facts:
        if label in OPTIONAL and OPTIONAL[label] not in raw:
            skipped.append(label)
            continue
        if not re.search(pat, raw):
            fails.append({"type": "맥락", "value": label, "reason": f"정본 값이 이 맥락으로 보고서에 없음: {pat}"})

    n_num = sum(1 for t, _ in checked if t == "수치")
    n_date = sum(1 for t, _ in checked if t == "날짜")
    result = {
        "auditedAt": dt.datetime.now().isoformat(timespec="seconds"),
        "report": str(REPORT.relative_to(ROOT)) if REPORT.is_relative_to(ROOT) else str(REPORT),
        "numbers_checked": n_num, "dates_checked": n_date,
        "citations_checked": len(cites), "citation_papers": len(set(cites)),
        "references_checked": len(ref_lines), "paths_checked": len(paths), "context_facts_checked": len(facts) - len(skipped), "context_facts_not_in_report": skipped,
        "structural_excluded": structural, "failures": fails,
    }
    if len(sys.argv) > 1:  # 시험용 파일 대조 시에는 결과 파일을 덮어쓰지 않음
        print(json.dumps(fails, ensure_ascii=False)[:1500]); sys.exit(1 if fails else 0)
    (HERE / "audit_report.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    n_fact = len(facts) - len(skipped)
    total = n_num + n_date + len(cites) + len(ref_lines) + len(paths) + n_fact
    ok = total - len(fails)
    rate = 100 * ok / total if total else 0
    print(f"정본 대조: 수치 {n_num}개, 날짜 {n_date}개, 본문 인용 {len(cites)}회({len(set(cites))}편), "
          f"참고문헌 {len(ref_lines)}건, 경로 {len(paths)}개, 핵심 주장 맥락 {n_fact}개(본문에 없는 세부 주장 {len(skipped)}개 제외) → 불일치 {len(fails)}건")
    for f in fails:
        print("  불일치:", f)
    if fails:
        sys.exit(1)
    log = f"""## 정본 대조 검증 로그

- 검증 스크립트: `analysis/final_report/audit.py` · 결과 파일: `analysis/final_report/audit_report.json`
- 검증 일시: {result['auditedAt']}
- 대조한 정본: `analysis/REPORT.md`, `analysis/tables/` 11종, `data/processed/processing_summary.json`, `data/collection_log.json`, `data/population.csv`, `review/REPORT.md`, `review/output/` 서지 98건, `pipeline/` 설정값
- 대조 결과

| 항목 | 대조 건수 | 불일치 |
|---|---|---|
| 본문 수치 | {n_num} | 0 |
| 날짜 | {n_date} | 0 |
| 본문 인용(저자·연도) | {len(cites)}회, {len(set(cites))}편 | 0 |
| 참고문헌 서지(저자·연도·제목·학술지·DOI) | {len(ref_lines)} | 0 |
| 저장소 파일 경로 | {len(paths)} | 0 |
| 핵심 주장 맥락(정본에서 값을 다시 계산해 대상·값 쌍을 대조) | {n_fact} | 0 |

- 수치가 아닌 구조 번호로 제외한 항목: {', '.join(f'{k} {v}개' for k, v in structural.items())}
- 이 검증 로그 구역 자체의 숫자는 대조 대상에서 제외했다.
- 검증 범위: 수치·날짜·인용·참고문헌·경로가 정본에 존재하는지를 확인한다. 해석과 논증의 타당성, 한글로 적은 수(예: '세 가지')는 자동 검증 대상이 아니다.

**정본 일치율 {rate:.0f}%, 환각·오류 0건 검증 완료**"""
    (HERE / "audit_log.md").write_text(log, encoding="utf-8")


if __name__ == "__main__":
    main()
