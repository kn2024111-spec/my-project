"""최종 정책분석보고서 빌드: 본문 원고(template_*.md) + 정본 표·그림·참고문헌 → analysis/FINAL_REPORT.md, .docx

- 표의 수치는 analysis/tables/*.csv 에서 그대로 읽어 넣는다(손으로 옮겨 적지 않음).
- 참고문헌은 본문 인용을 review/output/included_library.json(서지 검증 98건)과 맞춰 자동 생성한다.
  라이브러리에 없는 인용이 하나라도 있으면 빌드를 멈춘다.
- 빌드 후 audit.py 로 정본 전수 대조를 실행하고, 불일치가 0건일 때만 검증 로그를 붙이고 .docx 를 만든다.

실행: python analysis/final_report/build.py
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
ANALYSIS = ROOT / "analysis"
TAB = ANALYSIS / "tables"
LIB = ROOT / "review" / "output" / "included_library.json"
OUT_MD = ANALYSIS / "FINAL_REPORT.md"
OUT_DOCX = ANALYSIS / "FINAL_REPORT.docx"
LOG_START, LOG_END = "<!-- AUDIT_LOG_START -->", "<!-- AUDIT_LOG_END -->"

# 본문 인용 표기 → (제1저자 성으로 끝나는 문자열, 연도, 공저자 여부, 제목 앞부분)  ※ 제목으로 논문을 한 건으로 특정
CITATIONS = {
    "Stavisky 외(2012)": ("Stavisky", 2012, True, "Demographics and economic burden"),
    "Rand 외(2018)": ("Rand", 2018, True, "Strategies to Reduce the Euthanasia"),
    "Yoo 외(2022)": ("Yoo", 2022, True, "Empirical Analysis on Factors"),
    "Morris 외(2011)": ("Morris", 2011, True, "Trends in intake and outcome data for animal shelters in Colorado"),
    "Morris 외(2014)": ("Morris", 2014, True, "Trends in Intake and Outcome Data for Animal Shelters in a Large"),
    "Hawes 외(2019)": ("Hawes", 2019, True, "Temporal trends in intake and outcome data"),
    "Hawes 외(2022)": ("Hawes", 2022, True, "Temporal trends in intake category data"),
    "Hawes 외(2020)": ("Hawes", 2020, True, "Factors Informing the Return of Adopted"),
    "Rodriguez 외(2022)": ("Rodriguez", 2022, True, "Trends in Intake and Outcome Data From U.S."),
    "Sandøe 외(2019)": ("Sandøe", 2019, True, "Shelters Reflect but Cannot Solve"),
    "Leij 외(2023)": ("Leij", 2023, True, "Quantification of a shelter cat population"),
    "Yan 외(2023)": ("Yan", 2023, True, "Trends in Animal Shelter Management"),
    "Jardim 외(2026)": ("Jardim", 2026, True, "Trends in Intake, Length of Stay"),
    "Brown 외(2013)": ("Brown", 2013, True, "Effects of Phenotypic Characteristics"),
    "Protopopova 외(2014)": ("Protopopova", 2014, True, "In-Kennel Behavior"),
    "Gunter 외(2019)": ("Gunter", 2019, True, "Evaluating the effects of a temporary fostering"),
    "Mavrovouniotis(2026)": ("Mavrovouniotis", 2026, False, "Changes in live release rates"),
    "Mavrovouniotis 외(2026)": ("Mavrovouniotis", 2026, True, "Shelter Dog Census Changes"),
    "Song(2026)": ("Song", 2026, False, "County-level shelter outcome profiles"),
    "Lee(2026)": ("Lee", 2026, False, "An Analysis of Differences in Treatment Methods"),
    "Lee(2025)": ("Lee", 2025, False, "Analysis of Medical Treatment Status"),
    "Lancaster 외(2015)": ("Lancaster", 2015, True, "Problems Associated with the Microchip"),
    "Vučinić 외(2015)": ("Vučinić", 2015, True, "Visibly Marked and Microchipped"),
    "Siettou(2026)": ("Siettou", 2026, False, "Awareness of and engagement with microchipping"),
    "Siettou 외(2024)": ("Siettou", 2024, True, "An Overview of Greece"),
    "Kremer(2021)": ("Kremer", 2021, False, "A New Web-Based Tool"),
    "유민영 외(2015)": ("유민영", 2015, True, "Evaluation of Animals Resister System"),
    "Karsten 외(2017)": ("Karsten", 2017, True, "An observational study of the relationship between Capacity for Care"),
    "Hurley(2022)": ("Hurley", 2022, False, "The Evolving Role of Triage"),
    "Kreisler 외(2022)": ("Kreisler", 2022, True, "The Impact of Incorporating Multiple Best Practices"),
    "Anderson 외(2013)": ("Anderson", 2013, True, "Euthanasia in Animal Shelters"),
    "Vinic 외(2019)": ("Vinic", 2019, True, "Survey of Massachusetts Animal Shelter"),
    "Reed 외(2026)": ("Reed", 2026, True, "A Survey-Based Descriptive Study"),
    "Fatjó 외(2015)": ("Fatjó", 2015, True, "Epidemiology of Dog and Cat Abandonment"),
    "Wang(2025)": ("Wang", 2025, False, "Comparative Analysis and Optimization"),
    "Edinboro 외(2016)": ("Edinboro", 2016, True, "Association between a shelter-neuter-return"),
    "Spehar 외(2020)": ("Spehar", 2020, True, "The Impact of Return-to-Field"),
    "Oh 외(2021)": ("Oh", 2021, True, "Jeju Animal Shelter"),
    "Sung 외(2026)": ("Sung", 2026, True, "A Study on Activating Foster Care"),
    "Reese(2022)": ("Reese", 2022, False, "Community factors and animal shelter outcomes"),
    "Ly 외(2021)": ("Ly", 2021, True, "Inequitable Flow of Animals"),
    "Neal 외(2024)": ("Neal", 2024, True, "Examining the Relationship Between Social Vulnerability"),
    "Galvis 외(2015)": ("Galvis", 2015, True, "Monitoring techniques in the capture"),
}
CITE_RE = re.compile(r"([A-Za-z가-힣À-ž]+(?: 외)?\((?:19|20)\d{2}\))")


def comma(v):
    return f"{int(round(float(v))):,}"


def d1(v):
    return f"{float(v):.1f}"


def table_md(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def read(name):
    return pd.read_csv(TAB / f"{name}.csv", encoding="utf-8-sig")


def occupancy_summary():
    df = read("10_occupancy_est")
    s = df["추정 보호 두수"]
    first, last = df.iloc[0, 0], df.iloc[-1, 0]
    max_day = df.iloc[s.idxmax(), 0]
    vals = (round(s.mean()), int(s.min()), int(s.max()), max_day)
    # analysis/REPORT.md 에 적힌 정본 값과 같아야 한다
    report = (ANALYSIS / "REPORT.md").read_text(encoding="utf-8")
    m = re.search(r"평균 \*\*(\d+)마리\*\*, 최소 (\d+)마리, 최대 (\d+)마리\((\d{4}-\d{2}-\d{2})\)", report)
    assert m and (int(m[1]), int(m[2]), int(m[3]), m[4]) == vals, f"보호 두수 요약이 REPORT.md 와 다름: {vals}"
    return table_md(["구분", "값"], [
        ["산출 기간(최근 3년)", f"{first} ~ {last}"],
        ["평균 추정 보호 두수", f"{vals[0]}마리"],
        ["최소", f"{vals[1]}마리"],
        ["최대", f"{vals[2]}마리 ({vals[3]})"],
        ["과업지시서 기준 마릿수(2.3 다.)", "150~200마리"],
    ])


def build_tables():
    t = {}
    df = read("01_yearly")
    t["01_yearly"] = ("연도별 구조(공고) 건수와 인구 대비 지표", table_md(
        ["연도", "구조 건수", "집계 일수", "일평균", "인구", "인구 1천명당"],
        [[int(r["연도"]), comma(r["구조 건수"]), int(r["집계 일수"]), d1(r["일평균"]),
          comma(r["인구"]) if pd.notna(r["인구"]) else "미공표",
          f"{r['인구 1천명당']:.2f}" if pd.notna(r["인구 1천명당"]) else "-"] for _, r in df.iterrows()]))
    df = read("02_monthly_avg")
    t["02_monthly_avg"] = ("월별 평균 구조 건수(완결 연도 2019~2025년)", table_md(
        ["월", "평균 구조 건수"], [[f"{int(r['월'])}월", d1(r["완결 연도 평균 건수"])] for _, r in df.iterrows()]))
    df = read("03_weekday")
    t["03_weekday"] = ("요일별 구조 건수(발견일 기준)", table_md(
        ["요일", "건수", "비율(%)"], [[r["요일"], comma(r["건수"]), d1(r["비율(%)"])] for _, r in df.iterrows()]))
    df = read("04_species_by_year")
    t["04_species_by_year"] = ("연도별 축종 구성(건)", table_md(
        ["연도", "개", "고양이", "기타"],
        [[int(r["year"]), comma(r["개"]), comma(r["고양이"]), comma(r["기타"])] for _, r in df.iterrows()]))
    df = read("05_age_by_species")
    cols = ["1세 미만", "1~2세", "3~7세", "8세 이상"]
    t["05_age_by_species"] = ("축종별 추정 나이 분포(건)", table_md(
        ["축종"] + cols, [[r["species"]] + [comma(r[c]) for c in cols] for _, r in df.iterrows()]))
    oc = ["반환", "입양", "자연사", "안락사", "방사", "기증", "기타", "보호중"]
    df = read("06_outcome_count_by_year")
    t["06_outcome_count_by_year"] = ("연도별 처리 결과(건)", table_md(
        ["연도"] + oc, [[int(r["year"])] + [comma(r[c]) for c in oc] for _, r in df.iterrows()]))
    df = read("06_outcome_share_by_year")
    t["06_outcome_share_by_year"] = ("연도별 처리 결과 구성비(%)", table_md(
        ["연도"] + oc, [[int(r["year"])] + [d1(r[c]) for c in oc] for _, r in df.iterrows()]))
    df = read("07_days_to_outcome_est")
    t["07_days_to_outcome_est"] = ("처리 결과별 발견일부터 처리일(추정)까지 걸린 기간", table_md(
        ["처리 결과", "건수", "하위 25%(일)", "중앙값(일)", "상위 25%(일)"],
        [[r["outcome"], comma(r["count"]), d1(r["25%"]), d1(r["50%"]), d1(r["75%"])] for _, r in df.iterrows()]))
    df = read("08_gu")
    tot = df["건수"].sum()
    t["08_gu"] = ("구별 구조 건수(발견 장소 기준)", table_md(
        ["구", "건수", "비율(%)"], [[r["구"], comma(r["건수"]), d1(100 * r["건수"] / tot)] for _, r in df.iterrows()]))
    df = read("09_dong_top15")
    t["09_dong_top15"] = ("읍·면·동별 구조 건수 상위 15곳(추정)", table_md(
        ["순위", "읍·면·동(추정)", "건수"], [[i + 1, r["읍면동(추정)"], comma(r["건수"])] for i, r in df.iterrows()]))
    t["10_occupancy_est"] = ("추정 보호 두수 요약(일별 추정치는 원 파일 참고)", occupancy_summary())
    t["species_summary"] = ("개와 고양이의 문제 구조 비교", species_summary())
    return t


def species_summary():
    """축종별 구성·1세 미만 비율(전체 기간)과 처리 결과(2019~2025년 종료 건)를 한 표로 통합."""
    sp = read("04_species_by_year").drop(columns="year").sum()
    ag = read("05_age_by_species").set_index("species")
    df = pd.read_csv(ROOT / "data/processed/cheonan_rescues.csv", encoding="utf-8-sig")
    end = df[(df["year"] <= 2025) & (df["outcome"] != "보호중")]
    rows = []
    for k in ("개", "고양이"):
        v = end[end["species"] == k]["outcome"].value_counts(normalize=True) * 100
        rows.append([k, f"{comma(sp[k])} ({d1(100 * sp[k] / sp.sum())}%)",
                     d1(100 * ag.loc[k, "1세 미만"] / ag.loc[k].sum())] + [d1(v[o]) for o in ("반환", "입양", "자연사", "안락사")])
    return table_md(["축종", "구조 건수(구성비)", "1세 미만 비율(%, 추정)", "반환(%)", "입양(%)", "자연사(%)", "안락사(%)"], rows) + \
        "\n\n주: 구조 건수·1세 미만 비율은 전체 기간, 처리 결과 비율은 완결 연도(2019~2025년) 종료 건 기준. 기타 축종(137건)은 생략."


SOURCES = {"species_summary": "`data/processed/cheonan_rescues.csv`, `analysis/tables/04_species_by_year.csv`, `analysis/tables/05_age_by_species.csv`"}

FIGS = {
    "01_yearly": "연도별 구조(공고) 건수",
    "02_month_weekday": "월별 평균·요일별 구조 건수",
    "03_species_age": "축종 구성과 추정 나이 분포",
    "04_outcomes": "연도별 처리 결과 구성",
    "05_days_to_outcome": "처리 결과별 소요일(추정)",
    "06_dong_top15": "읍·면·동별 구조 건수 상위 15곳",
    "07_occupancy_est": "추정 보호 두수 추이(최근 3년)",
}


def resolve_citations(text):
    lib = json.loads(LIB.read_text(encoding="utf-8"))
    found = sorted(set(CITE_RE.findall(text)))
    unknown = [c for c in found if c not in CITATIONS]
    if unknown:
        sys.exit(f"정본 인용 목록에 없는 인용 표기: {unknown}")
    papers = {}
    for key in found:
        sur, year, multi, title = CITATIONS[key]
        hits = [p for p in lib if p["year"] == year and p["title"].startswith(title)
                and p["authors"][0].endswith(sur) and (len(p["authors"]) > 1) == multi]
        if len(hits) != 1:
            sys.exit(f"인용 {key}: 98건 라이브러리에서 정확히 1건으로 특정되지 않음({len(hits)}건)")
        papers[key] = hits[0]
    refs = sorted(papers.values(), key=lambda p: (p["authors"][0].split()[-1].lower(), p["year"]))
    lines = [f"- {', '.join(p['authors'])} ({p['year']}). {p['title']}. *{p['venue']}*. {p['url']}" for p in refs]
    return "\n".join(lines), papers


def check_numbering(text):
    """표·그림 번호가 장별로 1부터 빠짐없이 이어지고, 본문이 가리키는 번호가 모두 실제로 있는지 확인."""
    caps = {"표": re.findall(r"(?m)^\*\*<표 (\d+)-(\d+)>", text), "그림": re.findall(r"(?m)^\*\*\[그림 (\d+)-(\d+)\]", text)}
    for kind, lst in caps.items():
        seen = {}
        for ch, n in lst:
            expect = seen.get(ch, 0) + 1
            assert int(n) == expect, f"{kind} {ch}-{n} 번호가 순서에 맞지 않음(기대 {ch}-{expect})"
            seen[ch] = int(n)
    have_t = {f"{a}-{b}" for a, b in caps["표"]}
    have_f = {f"{a}-{b}" for a, b in caps["그림"]}
    bad = [r for r in re.findall(r"<표 (\d+-\d+)>", text) if r not in have_t] + \
          [r for r in re.findall(r"\[그림 (\d+-\d+)\]", text) if r not in have_f]
    assert not bad, f"본문이 가리키는 표·그림 번호가 없음: {bad}"
    assert 10 <= len(have_t) <= 12, f"표 {len(have_t)}개(10~12개여야 함)"
    assert 5 <= len(have_f) <= 6, f"그림 {len(have_f)}개(5~6개여야 함)"
    print(f"번호 검증: 표 {len(have_t)}개, 그림 {len(have_f)}개, 장별 연번·상호참조 이상 없음")


def build_toc(text):
    """본문의 장·절 제목, 표 제목, 그림 제목을 그대로 뽑아 목차 페이지를 만든다(본문은 바꾸지 않음)."""
    body = text.split("<!-- PAGEBREAK -->", 1)[1]
    heads, tabs, figs = [], [], []
    for line in body.splitlines():
        if line.startswith("## ") and not line.startswith("## 정본 대조"):
            heads.append(f"- {line[3:].strip()}")
        elif line.startswith("### ") and not line.startswith("### 정본 자료"):
            # '1. 제목'이 번호 목록으로 해석되지 않도록 마침표를 이스케이프
            heads.append("    - " + re.sub(r"^(\d+)\.", r"\1\\.", line[4:].strip()))
        m = re.match(r"^\*\*<표 (\d+-\d+)> (.+)\*\*$", line)
        if m:
            tabs.append(f"- <표 {m[1]}> {m[2]}")
        m = re.match(r"^\*\*\[그림 (\d+-\d+)\] (.+)\*\*$", line)
        if m:
            figs.append(f"- [그림 {m[1]}] {m[2]}")
    return ("<!-- TOC_START -->\n## 목차\n\n" + "\n".join(heads)
            + "\n\n<!-- PAGEBREAK -->\n\n### 표 목록\n\n" + "\n".join(tabs)
            + "\n\n### 그림 목록\n\n" + "\n".join(figs)
            + "\n<!-- TOC_END -->\n\n<!-- PAGEBREAK -->"), len(heads), len(tabs), len(figs)


def main():
    text = "\n\n".join((HERE / f"template_{i}.md").read_text(encoding="utf-8") for i in (1, 2, 3))
    tables = build_tables()
    order_t, order_f = [], []

    def put_table(m):
        key, no = m[1], m[2]
        order_t.append(key)
        cap, md = tables[key]
        src = SOURCES.get(key, f"`analysis/tables/{key}.csv`")
        return f"**<표 {no}> {cap}**\n\n{md}\n\n자료: {src}"

    def put_fig(m):
        key, no = m[1], m[2]
        order_f.append(key)
        return f"![{FIGS[key]}](figures/{key}.png)\n\n**[그림 {no}] {FIGS[key]}**\n\n자료: `analysis/figures/{key}.png`"

    text = re.sub(r"\{\{TABLE:(\w+)\|(\d+-\d+)\}\}", put_table, text)
    text = re.sub(r"\{\{FIG:(\w+)\|(\d+-\d+)\}\}", put_fig, text)
    assert "{{TABLE" not in text and "{{FIG" not in text, "처리되지 않은 표·그림 자리표시"
    check_numbering(text)

    body_for_cites = text.split("## 참고문헌")[0]
    refs, papers = resolve_citations(body_for_cites)
    text = text.replace("{{REFERENCES}}", refs)
    text = text.replace("{{AUDIT_LOG}}", f"{LOG_START}\n{LOG_END}")
    # 표지 다음 쪽에 목차 삽입
    toc, n_h, n_t, n_f = build_toc(text)
    cover, rest = text.split("<!-- PAGEBREAK -->", 1)
    text = cover + "<!-- PAGEBREAK -->\n\n" + toc + rest
    print(f"목차: 장·절 {n_h}개, 표 {n_t}개, 그림 {n_f}개")
    OUT_MD.write_text(text, encoding="utf-8")
    (HERE / "citations.json").write_text(json.dumps(
        {k: {"title": v["title"], "year": v["year"], "url": v["url"]} for k, v in sorted(papers.items())},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"본문 작성: 정본 CSV 표 {len(order_t)}개, 그림 {len(order_f)}개, 인용 논문 {len(papers)}건")

    # 정본 전수 대조
    r = subprocess.run([sys.executable, str(HERE / "audit.py")], capture_output=True, text=True)
    print(r.stdout, end="")
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        sys.exit("정본 대조에서 불일치가 발견되어 멈췄어요. audit_report.json 을 확인하세요.")
    log = (HERE / "audit_log.md").read_text(encoding="utf-8")
    text = re.sub(re.escape(LOG_START) + r".*?" + re.escape(LOG_END), f"{LOG_START}\n{log}\n{LOG_END}", text, flags=re.S)
    OUT_MD.write_text(text, encoding="utf-8")

    # docx: 장 사이 쪽 나눔을 넣고 pandoc 으로 변환
    docx_src = text.replace("<!-- PAGEBREAK -->", '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```')
    tmp = HERE / "_docx_source.md"
    tmp.write_text(docx_src, encoding="utf-8")
    subprocess.run(["pandoc", str(tmp), "-f", "markdown-implicit_figures", "-t", "docx",
                    "--resource-path", str(ANALYSIS), "--reference-doc", str(HERE / "reference.docx"),
                    "-o", str(OUT_DOCX)], check=True)
    tmp.unlink()
    subprocess.run([sys.executable, str(HERE / "docx_style.py"), str(OUT_DOCX)], check=True)
    print(f"완료: {OUT_MD.relative_to(ROOT)}, {OUT_DOCX.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
