"""`data/raw` の読み込みのユニットテスト。"""

import shutil
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from japan_takehome.calculators.income_tax import (
    apply_brackets,
    calculate_salary_income_deduction,
    find_basic_deduction,
)
from japan_takehome.calculators.resident_tax import calculate_income_levy
from japan_takehome.loaders.raw import SystemData, load_system_data
from japan_takehome.models.conditions import DEFAULT_CONDITIONS, TARGET_YEARS
from japan_takehome.models.system import ResidentTaxBracket, ResidentTaxPerCapita, TaxReduction

REPO_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_YEARS = list(TARGET_YEARS)
"""現在 `data/raw` に収録済みの年。対象期間（`TARGET_YEARS`）と一致していることを検査する。

年を追加するときは `TARGET_YEARS` を延ばすだけでよく、このファイルを直す必要はない。
"""

AHEAD_YEARS = [2027]
"""対象年（`TARGET_YEARS`）より先に収録した年。

制度ごとに公表時期が違うため、確定した制度から先に入れる。全テーブルが揃うまで
`available_years` には出ないので、生成データセットには現れない（Issue #26）。
"""

RECORDED_YEARS = EXPECTED_YEARS + AHEAD_YEARS
"""令和 9 年分が確定している所得税の 3 テーブルが持つ年。"""


class TestLoadSystemData:
    def test_収録済みの年をすべて読める(self, system_data: SystemData) -> None:
        assert system_data.available_years == EXPECTED_YEARS

    def test_年ごとの制度パラメータを組み立てられる(self, system_data: SystemData) -> None:
        for year in EXPECTED_YEARS:
            system = system_data.for_year(year)
            assert system.year == year
            assert system.health_grades
            assert system.pension_grades
            assert system.income_tax_brackets

    def test_収録済みの年はすべて計算できる(self, system_data: SystemData) -> None:
        # available_years に出た年で for_year が落ちないこと。標準報酬月額表は年ではなく
        # valid_from で持つため、料率だけ揃っていて等級表がない年を弾く必要がある。
        for year in system_data.available_years:
            system_data.for_year(year)

    def test_等級表が適用できない年は収録済みに含めない(self, system_data: SystemData) -> None:
        earliest = min(t.valid_from for t in system_data.remuneration_tables["health"])

        assert all(year >= earliest for year in system_data.available_years)

    def test_未収録の年はエラーになる(self, system_data: SystemData) -> None:
        with pytest.raises(ValueError, match="1994 年の制度データが未収録"):
            system_data.for_year(1994)

    def test_必須テーブルが1つ欠けてもValueErrorになる(self, system_data: SystemData) -> None:
        # `for_year` が直接添字参照するテーブルは、すべて未収録チェックの対象でなければ
        # KeyError で落ちてエラーメッセージが揃わない。
        for field in (
            "health_insurance",
            "pension",
            "employment_insurance",
            "workers_accident",
            "child_care_contribution",
            "resident_tax_per_capita",
        ):
            table = getattr(system_data, field)
            # health_insurance だけキーが (年, 都道府県) のタプルなので、年で潰す。
            kept = {k: v for k, v in table.items() if (k[0] if isinstance(k, tuple) else k) != 2020}
            broken = system_data.model_copy(update={field: kept})

            with pytest.raises(ValueError, match="2020 年の制度データが未収録"):
                broken.for_year(2020)

    def test_住民税の出典は東京都特別区の用語で書く(self) -> None:
        """本データセットの対象は東京都特別区なので、出典も「都民税／特別区民税」で書く。

        条文は「道府県民税／市町村民税」なので、そちらを引くときは括弧で補う。
        混在すると「これは全国の話か、特別区の話か」が読み取れなくなる。
        """
        offenders = []
        for name in ("resident_tax_brackets", "resident_tax_per_capita"):
            path = REPO_ROOT / "data" / "raw" / f"{name}.csv"
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines()[1:], start=2):
                generic = any(term in line for term in ("市町村民税", "道府県民税"))
                local = any(term in line for term in ("特別区民税", "都民税"))
                # 条文の用語を引くのはよいが、特別区の用語を併記していないと読み手が迷う。
                if generic and not local:
                    offenders.append(f"{name}.csv:{number}")

        assert not offenders, f"条文の用語だけで書かれた行がある（特別区の用語を併記する）: {offenders}"

    def test_出典にMarkdown記法を混ぜない(self) -> None:
        """`source` は CSV と `system.json` にそのまま載る値なので、装飾記法を入れない。

        強調のつもりで `**...**` を書くと、下流でそのまま表示されてノイズになる。
        強調したいことは「注意：」のような素の日本語で書く。
        """
        offenders = []
        for path in sorted(REPO_ROOT.joinpath("data", "raw").glob("*.csv")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if "**" in line or "`" in line:
                    offenders.append(f"{path.name}:{number}")

        assert not offenders, f"data/raw に Markdown 記法が混ざっている: {offenders}"

    def test_すべての制度データに出典がある(self, system_data: SystemData) -> None:
        # 任意テーブル（special_income_tax / *_tax_reduction）も対象に含める。
        # 行があるなら出典は必須で、「任意」なのは行の有無だけ。
        records = [
            *system_data.health_insurance.values(),
            *system_data.pension.values(),
            *system_data.employment_insurance.values(),
            *system_data.remuneration_boundaries,
            *(t for tables in system_data.remuneration_tables.values() for t in tables),
            *(r for rows in system_data.salary_deduction.values() for r in rows),
            *(r for rows in system_data.basic_deduction.values() for r in rows),
            *(r for rows in system_data.income_tax_brackets.values() for r in rows),
            *(r for rows in system_data.resident_tax_brackets.values() for r in rows),
            *system_data.resident_tax_per_capita.values(),
            *(r for rows in system_data.resident_tax_adjustments.values() for r in rows),
            *(r for rows in system_data.special_income_tax.values() for r in rows),
            *system_data.income_tax_reduction.values(),
            *system_data.resident_tax_reduction.values(),
        ]
        assert records
        assert all(record.source.strip() for record in records)

    def test_出典が途中で切れていない(self, system_data: SystemData) -> None:
        # source に桁区切りのカンマを入れて引用符で囲み忘れると、CSV の列が溢れて
        # 出典が途中で切れる。閉じ括弧で終わっていることを目印に検出する。
        sources = [
            *(t.source for tables in system_data.remuneration_tables.values() for t in tables),
            *(r.source for r in system_data.health_insurance.values()),
            *(r.source for r in system_data.pension.values()),
            *(r.source for r in system_data.employment_insurance.values()),
        ]
        for source in sources:
            assert source.rstrip().endswith(("）", ")")), f"出典が途中で切れている可能性: …{source[-40:]}"

    def test_列数がヘッダーと合わない生データはエラーになる(self, tmp_path: Path) -> None:
        # カンマを含む値を引用符で囲み忘れた状態を再現する。
        (tmp_path / "health_insurance_rate.csv").write_text(
            "year,total_rate,employee_share,source\n2025,0.0991,0.5,下限は 92,000 円\n", encoding="utf-8"
        )

        with pytest.raises(ValueError, match="列数がヘッダーより多い"):
            load_system_data(tmp_path)

    def test_ファイルがなければエラーになる(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="制度データが見つからない"):
            load_system_data(tmp_path)


class TestEmploymentInsurance:
    """雇用保険は対象期間の全年を収録済み（#4）。他の制度より先行している。"""

    def test_対象期間の全年が欠けなく収録されている(self, system_data: SystemData) -> None:
        years = sorted(system_data.employment_insurance)

        assert years == EXPECTED_YEARS

    def test_事業主負担は労働者負担に雇用保険二事業分を上乗せした率になる(self, system_data: SystemData) -> None:
        # 一般の事業の雇用保険二事業の料率（事業主のみ負担）は 3/1000 か 3.5/1000 のいずれか。
        # 転記ミスがあればこの不変条件が壊れる。
        for year, rate in sorted(system_data.employment_insurance.items()):
            business_levy = rate.employer_rate - rate.employee_rate
            assert business_levy in (Decimal("0.003"), Decimal("0.0035")), (
                f"{year} 年の雇用保険二事業の料率が {business_levy} になっている"
            )

    def test_労働者負担より事業主負担のほうが大きい(self, system_data: SystemData) -> None:
        for rate in system_data.employment_insurance.values():
            assert rate.employer_rate > rate.employee_rate


class TestHealthInsurance:
    """健康保険も対象期間の全年を収録済み（#6）。"""

    def test_対象期間の全年が欠けなく収録されている(self, system_data: SystemData) -> None:
        assert sorted({year for year, _ in system_data.health_insurance}) == EXPECTED_YEARS

    def test_政管健保の時代は全国一律の2水準しかない(self, system_data: SystemData) -> None:
        # 都道府県単位保険料率は平成21年9月分から。それ以前は全国一律で 8.2% と 8.5% のみ。
        rates = {rate.total_rate for (year, _), rate in system_data.health_insurance.items() if year <= 2009}

        assert rates == {Decimal("0.082"), Decimal("0.085")}

    def test_協会けんぽへの移行で料率が跳ね上がる(self, system_data: SystemData) -> None:
        assert system_data.health_insurance_for(2009, "東京都").total_rate == Decimal("0.082")
        assert system_data.health_insurance_for(2010, "東京都").total_rate == Decimal("0.0932")

    def test_全年で労使折半になっている(self, system_data: SystemData) -> None:
        for rate in system_data.health_insurance.values():
            assert rate.employee_share == Decimal("0.5")

    def test_総報酬制の導入で2003年に月額の料率が下がる(self, system_data: SystemData) -> None:
        # 賞与にも保険料がかかるようになった分、月額の料率は 8.5% → 8.2% へ。
        # 賞与を含めた実質では引上げだが、本データセットは賞与なしを前提とするため下がる。
        assert system_data.health_insurance_for(2002, "東京都").total_rate == Decimal("0.085")
        assert system_data.health_insurance_for(2003, "東京都").total_rate == Decimal("0.082")

    def test_都道府県単位保険料率は2010年から47都道府県ぶんある(self, system_data: SystemData) -> None:
        # 平成21年9月分から都道府県単位保険料率。基準日が4月1日なので2009年はまだ全国一律。
        by_year: dict[int, set[str]] = {}
        for year, prefecture in system_data.health_insurance:
            by_year.setdefault(year, set()).add(prefecture)

        assert all(by_year[year] == {"全国"} for year in range(1995, 2010))
        assert all(len(by_year[year]) == 47 for year in range(2010, 2027))

    def test_全国一律の年はどの都道府県を指定しても同じ行に落ちる(self, system_data: SystemData) -> None:
        nationwide = system_data.health_insurance_for(2005, "全国")

        assert system_data.health_insurance_for(2005, "東京都") is nationwide
        assert system_data.health_insurance_for(2005, "佐賀県") is nationwide

    def test_都道府県で料率が違う(self, system_data: SystemData) -> None:
        # 2026年度は新潟が最低・佐賀が最高。全国一律だった頃との差がここで出る。
        assert system_data.health_insurance_for(2026, "新潟県").total_rate == Decimal("0.0921")
        assert system_data.health_insurance_for(2026, "東京都").total_rate == Decimal("0.0985")
        assert system_data.health_insurance_for(2026, "佐賀県").total_rate == Decimal("0.1055")

    def test_同じ年と都道府県が重複しているとValueErrorになる(self, tmp_path: Path) -> None:
        # 1 年 47 行あるので _by_year が使えない。dict 内包表記だと後勝ちで黙って落ちてしまう。
        raw_dir = tmp_path / "raw"
        shutil.copytree(Path("data/raw"), raw_dir)
        target = raw_dir / "health_insurance_rate.csv"
        lines = target.read_text(encoding="utf-8").splitlines()
        duplicated = next(line for line in lines if line.startswith("2026,東京都,"))
        target.write_text("\n".join([*lines, duplicated]) + "\n", encoding="utf-8")

        with pytest.raises(ValueError, match="2026 年・東京都 のレコードが重複している"):
            load_system_data(raw_dir)

    def test_収録にない都道府県はValueErrorになる(self, system_data: SystemData) -> None:
        # 2010年以降はフォールバック先の「全国」も無いので、綴り違いは黙って通さない。
        with pytest.raises(ValueError, match="2026 年・東京 の健康保険料率が未収録"):
            system_data.health_insurance_for(2026, "東京")

    def test_等級表は下限の引上げを経て上下に拡大していく(self, system_data: SystemData) -> None:
        # 1995〜2000: 92,000〜980,000（40）→ 2001〜2006: 98,000〜980,000（39）
        # → 2007〜2015: 58,000〜1,210,000（47）→ 2016〜: 58,000〜1,390,000（50）
        shape = {}
        for year in (1995, 2001, 2007, 2016):
            grades = system_data.expand(system_data.table_for("health", year))
            shape[year] = (len(grades), grades[0].standard_amount, grades[-1].standard_amount)

        assert shape == {
            1995: (40, 92_000, 980_000),
            2001: (39, 98_000, 980_000),
            2007: (47, 58_000, 1_210_000),
            2016: (50, 58_000, 1_390_000),
        }


class TestPension:
    """厚生年金も対象期間の全年を収録済み（#5）。"""

    def test_対象期間の全年が欠けなく収録されている(self, system_data: SystemData) -> None:
        years = sorted(system_data.pension)

        assert years == EXPECTED_YEARS

    def test_2005年から2017年は毎年0354パーセントずつ引き上げられる(self, system_data: SystemData) -> None:
        # 平成16年10月から毎年9月に 3.54/1000 ずつ引き上げる仕組み。基準日が 4 月 1 日なので
        # データ上は 2005〜2017 年が等差になる。転記ミスがあればここで壊れる。
        step = Decimal("0.00354")
        for year in range(2006, 2018):
            current = system_data.pension[year].total_rate
            previous = system_data.pension[year - 1].total_rate
            assert current - previous == step, f"{year} 年の引上げ幅が {current - previous} になっている"

    def test_2018年以降は183パーセントで固定される(self, system_data: SystemData) -> None:
        for year in range(2018, 2026):
            assert system_data.pension[year].total_rate == Decimal("0.183")

    def test_総報酬制の導入で2003年に料率が下がる(self, system_data: SystemData) -> None:
        # 賞与にも同率が課されるようになった分、月額の料率は 17.35% → 13.58% へ下がった。
        assert system_data.pension[2002].total_rate == Decimal("0.1735")
        assert system_data.pension[2003].total_rate == Decimal("0.1358")

    def test_全年で労使折半になっている(self, system_data: SystemData) -> None:
        for rate in system_data.pension.values():
            assert rate.employee_share == Decimal("0.5")


class TestIncomeTax:
    """所得税の速算表と復興特別所得税は対象期間の全年を収録済み（#8）。"""

    def test_対象期間の全年と先行収録年が欠けなく収録されている(self, system_data: SystemData) -> None:
        assert sorted(system_data.income_tax_brackets) == RECORDED_YEARS

    def test_段階数は5から4を経て6そして7になる(self, system_data: SystemData) -> None:
        # 財務省「所得税の税率構造の推移」の刻み数と一致すること。
        steps = {y: len(system_data.income_tax_brackets[y]) for y in (1998, 1999, 2006, 2007, 2014, 2015)}

        assert steps == {1998: 5, 1999: 4, 2006: 4, 2007: 6, 2014: 6, 2015: 7}

    def test_最高税率は50から37を経て40そして45になる(self, system_data: SystemData) -> None:
        def top_rate(year: int) -> Decimal:
            brackets = system_data.income_tax_brackets[year]
            return max(brackets, key=lambda b: (b.upper_bound is None, b.upper_bound or 0)).rate

        assert [top_rate(y) for y in (1998, 1999, 2007, 2015)] == [
            Decimal("0.50"),
            Decimal("0.37"),
            Decimal("0.40"),
            Decimal("0.45"),
        ]

    @pytest.mark.parametrize("year", [1995, 1999, 2007, 2015, 2025])
    def test_速算表は区分の境目で連続する(self, system_data: SystemData, year: int) -> None:
        # 速算表控除額は境目で税額が連続することから導いた値なので、ここが妥当性の担保になる。
        brackets = system_data.income_tax_brackets[year]

        for bracket in brackets:
            if bracket.upper_bound is None:
                continue
            before = apply_brackets(brackets, bracket.upper_bound)
            after = apply_brackets(brackets, bracket.upper_bound + 1)
            # 1 円増えても税額は変わらない（増分は最大でも 1 × 45% で、円未満切捨てにより 0）。
            # 控除額の転記を 1 円でも誤れば差が出るので、厳密な等号で固定する。
            assert after == before, f"{year} 年の {bracket.upper_bound:,} 円で不連続（{before:,} → {after:,}）"

    def test_復興特別所得税は2026年まで税率2_1パーセント(self, system_data: SystemData) -> None:
        rates = {rate.rate for year, rows in system_data.special_income_tax.items() for rate in rows if year <= 2026}

        assert sorted(y for y in system_data.special_income_tax if y <= 2026) == [
            y for y in EXPECTED_YEARS if y >= 2013
        ]
        assert rates == {Decimal("0.021")}

    def test_復興特別所得税は2012年以前にない(self, system_data: SystemData) -> None:
        assert all(year >= 2013 for year in system_data.special_income_tax)

    def test_2027年から付加税が2種類になる(self, system_data: SystemData) -> None:
        # 令和 9 年分から防衛特別所得税 1% が加わり、復興特別所得税は 2.1% → 1.1% へ。
        # 対象年（TARGET_YEARS）はまだ 2026 までなので生成データセットには現れない。
        surtaxes = {rate.name: rate.rate for rate in system_data.special_income_tax[2027]}

        assert surtaxes == {"復興特別所得税": Decimal("0.011"), "防衛特別所得税": Decimal("0.01")}

    def test_付加税の合計は2027年も2_1パーセントのまま(self, system_data: SystemData) -> None:
        # 防衛特別所得税の創設と復興特別所得税の引下げが同額なので、単年の負担は変わらない。
        # 差が出るのは復興特別所得税が終わる令和 30 年分以降。
        total = sum(rate.rate for rate in system_data.special_income_tax[2027])

        assert total == sum(rate.rate for rate in system_data.special_income_tax[2026])


class TestResidentTax:
    """住民税も対象期間の全年を収録済み（#7）。

    年 N の行は「年 N の所得に課される住民税」＝ 年度 N+1 の制度（`docs/assumptions.md`）。
    """

    def test_対象期間の全年が欠けなく収録されている(self, system_data: SystemData) -> None:
        assert sorted(system_data.resident_tax_brackets) == RECORDED_YEARS
        assert sorted(system_data.resident_tax_per_capita) == RECORDED_YEARS

    def test_最高税率は15から13を経て一律10になる(self, system_data: SystemData) -> None:
        def top_rate(year: int) -> Decimal:
            brackets = system_data.resident_tax_brackets[year]
            return max(brackets, key=lambda b: (b.upper_bound is None, b.upper_bound or 0)).rate

        # 平成11年度の恒久的減税で 15% → 13%、平成19年度の税源移譲で一律 10%。
        assert [top_rate(y) for y in (1997, 1998, 2005, 2006)] == [
            Decimal("0.15"),
            Decimal("0.13"),
            Decimal("0.13"),
            Decimal("0.10"),
        ]

    def test_税源移譲後は単一区分になる(self, system_data: SystemData) -> None:
        for year in range(1995, 2006):
            assert len(system_data.resident_tax_brackets[year]) == 3
        for year in (y for y in EXPECTED_YEARS if y >= 2006):
            assert len(system_data.resident_tax_brackets[year]) == 1

    @pytest.mark.parametrize("year", [1995, 1998, 2006, 2025])
    def test_速算表は区分の境目で連続する(self, system_data: SystemData, year: int) -> None:
        brackets = system_data.resident_tax_brackets[year]

        for edge in (2_000_000, 7_000_000):
            before = calculate_income_levy(brackets, edge)
            after = calculate_income_levy(brackets, edge + 1)
            assert after == before, f"{year} 年の {edge:,} 円で不連続（{before:,} → {after:,}）"

    def test_調整控除は税源移譲と同時に始まる(self, system_data: SystemData) -> None:
        # 調整控除は平成19年度分から＝2006 年の所得から。
        assert 2005 not in system_data.resident_tax_adjustments
        assert [a.difference for a in system_data.resident_tax_adjustments[2006]] == [50_000]
        assert sorted(system_data.resident_tax_adjustments) == [y for y in RECORDED_YEARS if y >= 2006]

    def test_均等割は復興財源の上乗せで5000円になる(self, system_data: SystemData) -> None:
        # 平成26年度分から＝2013 年の所得から。令和6年度以降は森林環境税で同額が続く。
        levies = {y: system_data.resident_tax_per_capita[y].per_capita for y in (2012, 2013, 2022, 2023, 2025)}

        assert levies == {2012: 4_000, 2013: 5_000, 2022: 5_000, 2023: 5_000, 2025: 5_000}

    def test_均等割は4000円か5000円しかない(self, system_data: SystemData) -> None:
        assert {p.per_capita for p in system_data.resident_tax_per_capita.values()} == {4_000, 5_000}

    def test_均等割の内訳は復興財源で各500円上乗せされ森林環境税へ入れ替わる(self, system_data: SystemData) -> None:
        # 上乗せの 1,000 円が «復興財源（地方税）» から «森林環境税（国税）» に替わる。
        # 合計 5,000 円は動かないので、内訳を見ないと入れ替わりに気づけない（#68 の主目的）。
        def parts(year: int) -> tuple[int, int, int]:
            row = system_data.resident_tax_per_capita[year]
            return (row.prefectural, row.municipal, row.forest_environment)

        assert parts(2012) == (1_000, 3_000, 0)  # 上乗せ前
        assert parts(2013) == (1_500, 3_500, 0)  # 復興財源を各 500 円
        assert parts(2022) == (1_500, 3_500, 0)  # 復興財源の最終年度（令和5年度分）
        assert parts(2023) == (1_000, 3_000, 1_000)  # 令和6年度分から森林環境税へ
        assert parts(2026) == (1_000, 3_000, 1_000)

    def test_均等割の内訳は全年で合計が均等割と一致する(self, system_data: SystemData) -> None:
        mismatched = {
            year: (row.prefectural, row.municipal, row.forest_environment, row.per_capita)
            for year, row in system_data.resident_tax_per_capita.items()
            if row.prefectural + row.municipal + row.forest_environment != row.per_capita
        }

        assert not mismatched, f"均等割の内訳の合計が食い違う年がある: {mismatched}"

    def test_所得割の内訳は税源移譲後の年だけ持つ(self, system_data: SystemData) -> None:
        # 1995〜2005 の 3 段階を道府県民税と市町村民税へどう割るかは一次資料に到達できていない。
        # 仮説値を入れず空のままにする（#68 の «決めどころ 1»）。
        for year in range(1995, 2006):
            for bracket in system_data.resident_tax_brackets[year]:
                assert (bracket.prefectural_rate, bracket.municipal_rate) == (None, None), f"{year} 年に仮説値がある"
        for year in (y for y in RECORDED_YEARS if y >= 2006):
            rates = {(b.prefectural_rate, b.municipal_rate) for b in system_data.resident_tax_brackets[year]}
            assert rates == {(Decimal("0.04"), Decimal("0.06"))}, f"{year} 年の内訳が都民税 4% ＋ 特別区民税 6% でない"

    def test_均等割の内訳の合計が食い違えば受け付けない(self) -> None:
        # ここが崩れると住民税の合計そのものが動く。行を読んだ時点で落とす。
        with pytest.raises(ValueError, match="均等割の内訳の合計"):
            ResidentTaxPerCapita(
                year=2025, per_capita=5_000, prefectural=1_000, municipal=3_000, forest_environment=0, source="テスト用"
            )

    def test_所得割の内訳の合計が税率と違えば受け付けない(self) -> None:
        with pytest.raises(ValueError, match="所得割の内訳の合計"):
            ResidentTaxBracket(
                year=2025,
                upper_bound=None,
                rate=Decimal("0.10"),
                deduction=0,
                prefectural_rate=Decimal("0.04"),
                municipal_rate=Decimal("0.05"),
                source="テスト用",
            )

    def test_所得割の内訳は片方だけでは受け付けない(self) -> None:
        # 片方だけ埋まっていると按分が黙って偏る（合計との一致も検査できない）。
        with pytest.raises(ValueError, match="揃えて持つ"):
            ResidentTaxBracket(
                year=2025,
                upper_bound=None,
                rate=Decimal("0.10"),
                deduction=0,
                prefectural_rate=Decimal("0.04"),
                source="テスト用",
            )


class TestRemunerationGrades:
    def test_適用開始年が対象年以下で最大の表を選ぶ(self, system_data: SystemData) -> None:
        # 厚生年金は 1995 年版・2001 年版・2017 年版・2021 年版がある。
        assert max(g.standard_amount for g in system_data.for_year(2013).pension_grades) == 620_000
        assert max(g.standard_amount for g in system_data.for_year(2020).pension_grades) == 620_000
        assert max(g.standard_amount for g in system_data.for_year(2025).pension_grades) == 650_000

    def test_厚生年金の1995年版は92000円から590000円の30等級(self, system_data: SystemData) -> None:
        # 平成6年11月〜平成12年9月の表。最低等級が 92,000 円で、2 等級目 98,000 円の下限は
        # 95,000 円（88,000 円を持つ後年の表では 93,000 円になる）。
        # 1995 年は他の制度データが未収録で for_year を通せないため、表定義から直接展開する。
        grades = system_data.expand(system_data.table_for("pension", 1995))

        assert len(grades) == 30
        assert grades[0].standard_amount == 92_000
        assert grades[0].upper_bound == 95_000
        assert grades[1].standard_amount == 98_000
        assert grades[1].lower_bound == 95_000
        assert grades[-1].standard_amount == 590_000

    def test_制度名が不正ならエラーになる(self, system_data: SystemData) -> None:
        with pytest.raises(ValueError, match="標準報酬月額表の制度名が不正"):
            system_data.table_for("kaigo", 2025)

    def test_厚生年金の等級額は健康保険の部分集合になっている(self, system_data: SystemData) -> None:
        # 報酬月額から標準報酬月額への対応は両制度で共通で、違うのは
        # 「どの等級が存在するか」と「等級番号」だけ。
        system = system_data.for_year(2025)
        health = {g.standard_amount for g in system.health_grades}
        pension = {g.standard_amount for g in system.pension_grades}

        assert pension < health
        assert max(health) == 1_390_000
        assert max(pension) == 650_000

    def test_施行前の等級表は対象期間の計算に影響しない(self, system_data: SystemData) -> None:
        # 令和7年 年金制度改正法による上限引上げ（2027 年 9 月〜）を先行して収録しているが、
        # 対象期間（〜2025 年）の計算には出てこないこと。
        future = {t.valid_from for t in system_data.remuneration_tables["pension"] if t.valid_from > 2025}

        assert future == {2028, 2029, 2030}
        assert max(g.standard_amount for g in system_data.for_year(2025).pension_grades) == 650_000

    def test_上限引上げ後の等級表は35等級で750000円まで(self, system_data: SystemData) -> None:
        tops = {}
        for table in system_data.remuneration_tables["pension"]:
            if table.valid_from < 2028:
                continue
            grades = system_data.expand(table)
            tops[table.valid_from] = (len(grades), grades[-1].standard_amount)

        assert tops == {2028: (33, 680_000), 2029: (34, 710_000), 2030: (35, 750_000)}

    def test_健康保険は2016年版で上限が引き上がる(self, system_data: SystemData) -> None:
        assert max(g.standard_amount for g in system_data.for_year(2013).health_grades) == 1_210_000
        assert max(g.standard_amount for g in system_data.for_year(2025).health_grades) == 1_390_000

    def test_各表は最低等級に下限がなく最高等級に上限がない(self, system_data: SystemData) -> None:
        for year in (2007, 2013, 2020, 2025):
            system = system_data.for_year(year)
            for grades in (system.health_grades, system.pension_grades):
                assert grades[0].lower_bound is None
                assert grades[-1].upper_bound is None


STATUTORY_STEPS = frozenset((year, upper) for year in (2026, 2027) for upper in (2_192_999, 2_195_999, 2_199_999))
"""給与所得控除の速算表のうち、**法律自体が不連続**な区分の境目（年, 上限）。

令和 8・9 年分は租税特別措置法の特例で給与収入 219.1 万〜220 万円の給与所得の金額が
145.1 / 145.3 / 145.6 万円に固定される（国税庁「令和 8 年 4 月 源泉所得税の改正のあらまし」）。
控除額はこの境目で 2,000 円前後さかのぼるが、転記ミスではなく法律どおり。
"""


class TestSalaryDeduction:
    """給与所得控除は対象期間の全年を収録済み（#8）。"""

    def test_対象期間の全年と先行収録年が欠けなく収録されている(self, system_data: SystemData) -> None:
        assert sorted(system_data.salary_deduction) == RECORDED_YEARS

    def test_速算表は区分の境目で連続する(self, system_data: SystemData) -> None:
        # 速算表の加算額は境目で控除額が連続することから導いた値なので、ここが妥当性の担保になる。
        # 法律自体が不連続な箇所だけは除く（下の定数）。
        for year, brackets in sorted(system_data.salary_deduction.items()):
            for bracket in brackets:
                if bracket.upper_bound is None or (year, bracket.upper_bound) in STATUTORY_STEPS:
                    continue
                before = calculate_salary_income_deduction(brackets, bracket.upper_bound)
                after = calculate_salary_income_deduction(brackets, bracket.upper_bound + 1)
                assert after == before, f"{year} 年の {bracket.upper_bound:,} 円で不連続"

    @pytest.mark.parametrize("year", [2026, 2027])
    def test_令和8_9年分の階段特例は法律どおり不連続になる(self, system_data: SystemData, year: int) -> None:
        # 除外した箇所が「たまたま連続していない」のではなく、法律の値と一致していることを確かめる。
        # 租税特別措置法 29 条の 4 第 2 項「令和八年又は令和九年において」。
        brackets = system_data.salary_deduction[year]
        expected = {
            2_191_000: 1_451_000,  # 219万1,000円以上219万3,000円未満
            2_193_000: 1_453_000,  # 219万3,000円以上219万6,000円未満
            2_196_000: 1_456_000,  # 219万6,000円以上220万円未満
            2_199_999: 1_456_000,
        }
        for income, salary_income in expected.items():
            deduction = calculate_salary_income_deduction(brackets, income)

            assert income - deduction == salary_income, f"給与収入 {income:,} 円の給与所得が合わない"

        # 220 万円以上は通常の速算表に戻る（30% + 8 万円）。
        assert calculate_salary_income_deduction(brackets, 2_200_000) == 740_000

    def test_1995年から2012年までは同じ速算表(self, system_data: SystemData) -> None:
        # 平成7年度改正から平成24年分まで改正がない。18 年分を同じ表で埋めている。
        shapes = {
            tuple((b.upper_bound, b.rate, b.addition) for b in sorted(rows, key=lambda b: b.upper_bound or 10**9))
            for year, rows in system_data.salary_deduction.items()
            if year <= 2012
        }

        assert len(shapes) == 1

    def test_控除の上限は段階的に引き下げられる(self, system_data: SystemData) -> None:
        # 上限は給与収入が十分高いところで頭打ちになる額として現れる。
        caps = {
            y: calculate_salary_income_deduction(system_data.salary_deduction[y], 20_000_000)
            for y in (2013, 2016, 2017, 2020, 2025)
        }

        assert caps == {2013: 2_450_000, 2016: 2_300_000, 2017: 2_200_000, 2020: 1_950_000, 2025: 1_950_000}

    def test_最低保障額は55万円へ下がって65万円へ戻る(self, system_data: SystemData) -> None:
        floors = {
            y: calculate_salary_income_deduction(system_data.salary_deduction[y], 1_000_000)
            for y in (2019, 2020, 2024, 2025)
        }

        assert floors == {2019: 650_000, 2020: 550_000, 2024: 550_000, 2025: 650_000}


class TestBasicDeduction:
    """基礎控除は対象期間の全年を収録済み（#7・#8 の共有ファイル）。"""

    def test_対象期間の全年と先行収録年が欠けなく収録されている(self, system_data: SystemData) -> None:
        assert sorted(system_data.basic_deduction) == RECORDED_YEARS

    def test_令和8年分の基礎控除は給与収入の境目から検算できる(self, system_data: SystemData) -> None:
        """国税庁の表の**別の列**（給与収入ベース）から控除額を突き合わせる。

        この表は「改正前」と「改正後」が横に並んでいて取り違えやすく、実際に
        132 万円超〜489 万円以下を改正前の 88 万円・68 万円のまま収録する誤りを出した。
        給与収入の境目は改正後の値とだけ整合するので、列を取り違えれば落ちる。

        国税庁「令和8年4月 源泉所得税の改正のあらまし」の表:
        合計所得 132 万円 = 給与収入 206 万円 / 489 万円 = 665 万 5,556 円 / 655 万円 = 850 万円
        （489 万円の境目は実際には給与収入 6,655,555 円。国税庁の括弧書きは 1 円の丸めがある）
        """
        system = system_data.for_year(2026)
        cases = {
            2_060_000: 1_040_000,  # 合計所得 132 万円ちょうど。改正前ならここから 88 万円に落ちていた
            6_655_555: 1_040_000,  # 合計所得 489 万円ちょうど（ここまで一律 104 万円）
            6_655_556: 670_000,  # 1 円超えると 67 万円へ落ちる
            8_500_000: 670_000,  # 合計所得 655 万円ちょうど
            8_500_001: 620_000,  # 超えると本則の 62 万円
        }
        actual = {}
        for income in cases:
            total_income = income - calculate_salary_income_deduction(system.salary_deduction, income)
            actual[income] = find_basic_deduction(system.basic_deduction, total_income).income_tax

        assert actual == cases

    def test_令和7年分と令和8年分で改正前後の値が入れ替わっている(self, system_data: SystemData) -> None:
        # 令和 7 年分は本則 58 万円 + 37/30/10/5 万円、令和 8 年分は本則 62 万円 + 42/5 万円。
        # 88 万円・68 万円は**令和 7 年分にしか現れない**（令和 8 年分に残っていたら取り違え）。
        by_year = {
            year: sorted({b.income_tax for b in system_data.basic_deduction[year]}, reverse=True)
            for year in (2025, 2026)
        }

        assert by_year[2025] == [950_000, 880_000, 680_000, 630_000, 580_000, 480_000, 320_000, 160_000, 0]
        assert by_year[2026] == [1_040_000, 670_000, 620_000, 480_000, 320_000, 160_000, 0]

    def test_2019年までは所得制限なしの38万円と33万円(self, system_data: SystemData) -> None:
        for year in range(1995, 2020):
            rows = system_data.basic_deduction[year]
            assert len(rows) == 1, f"{year} 年に所得制限の区分がある"
            assert (rows[0].upper_bound, rows[0].income_tax, rows[0].resident_tax) == (None, 380_000, 330_000)

    def test_2020年から逓減する仕組みが入る(self, system_data: SystemData) -> None:
        # 所得税は令和2年分、住民税は令和3年度分（＝2020 年の所得）から。切り替わる所得年が一致する。
        assert len(system_data.basic_deduction[2020]) == 4
        top = find_basic_deduction(system_data.basic_deduction[2020], 1_000_000)
        assert (top.income_tax, top.resident_tax) == (480_000, 430_000)

    def test_2025年の上乗せ特例は所得税だけに効く(self, system_data: SystemData) -> None:
        rows = system_data.basic_deduction[2025]
        assert find_basic_deduction(rows, 1_000_000).income_tax == 950_000
        assert find_basic_deduction(rows, 10_000_000).income_tax == 580_000
        # 上乗せ特例が効く範囲（合計所得 2,350 万円以下）では住民税は 43 万円で据え置き。
        # 改正は所得税だけなので、調整控除の基礎になる差 5 万円が動かない。
        assert {r.resident_tax for r in rows if r.upper_bound and r.upper_bound <= 23_500_000} == {430_000}
        # 2,400 万円超の逓減は住民税にもある（令和3年度分からの仕組み）。
        assert [r.resident_tax for r in rows if r.income_tax in (320_000, 160_000, 0)] == [290_000, 150_000, 0]


class TestTaxReduction:
    """減税措置は所得税と住民税で適用年がずれるため別ファイル（#9）。"""

    def test_所得税は特別減税から定率減税へ移り2024年に定額減税(self, system_data: SystemData) -> None:
        assert sorted(system_data.income_tax_reduction) == [1995, 1996, 1998, *range(1999, 2007), 2024]

    def test_1997年分の所得税は特別減税を実施していない(self, system_data: SystemData) -> None:
        # 橋本内閣が消費税率引上げと合わせて打ち切った年（財務省『平成財政史』）。
        assert 1997 not in system_data.income_tax_reduction

    def test_住民税は年度指定のため所得税と1年ずれる(self, system_data: SystemData) -> None:
        assert sorted(system_data.resident_tax_reduction) == [1995, 1997, *range(1998, 2006), 2023]

    def test_定率減税は所得税20パーセント住民税15パーセントで始まる(self, system_data: SystemData) -> None:
        income = system_data.income_tax_reduction[1999]
        resident = system_data.resident_tax_reduction[1999]

        assert (income.rate, income.cap) == (Decimal("0.20"), 250_000)
        assert (resident.rate, resident.cap) == (Decimal("0.15"), 40_000)

    def test_定率減税は半減してから廃止される(self, system_data: SystemData) -> None:
        # 所得税は平成18年分（2006 年）、住民税は平成18年度分（2005 年の所得）で半減。
        assert (system_data.income_tax_reduction[2006].rate, system_data.income_tax_reduction[2006].cap) == (
            Decimal("0.10"),
            125_000,
        )
        assert (system_data.resident_tax_reduction[2005].rate, system_data.resident_tax_reduction[2005].cap) == (
            Decimal("0.075"),
            20_000,
        )
        assert 2007 not in system_data.income_tax_reduction
        assert 2006 not in system_data.resident_tax_reduction

    def test_定額の年は率と上限を持たない(self, system_data: SystemData) -> None:
        fixed = {
            1998: (system_data.income_tax_reduction[1998], 38_000),
            2024: (system_data.income_tax_reduction[2024], 30_000),
            1997: (system_data.resident_tax_reduction[1997], 17_000),
            2023: (system_data.resident_tax_reduction[2023], 10_000),
        }
        for year, (reduction, amount) in fixed.items():
            assert reduction.fixed == amount, f"{year} 年の定額が {reduction.fixed}"
            assert (reduction.rate, reduction.cap) == (Decimal("0"), 0), f"{year} 年に定率も入っている"

    def test_定率と定額の併記は受け付けない(self) -> None:
        with pytest.raises(ValueError, match="定率と定額の両方"):
            TaxReduction(year=1998, name="特別減税", rate=Decimal("0.15"), cap=50_000, fixed=38_000, source="テスト用")

    def test_定率なのに上限がなければ受け付けない(self) -> None:
        with pytest.raises(ValueError, match="率と上限の両方が必要"):
            TaxReduction(year=1999, name="定率減税", rate=Decimal("0.20"), cap=0, fixed=0, source="テスト用")


class TestWorkersAccident:
    """労災保険は対象期間の全年を収録済み（#12）。事業主が全額を負担する。"""

    def test_対象期間の全年が欠けなく収録されている(self, system_data: SystemData) -> None:
        assert sorted(system_data.workers_accident) == EXPECTED_YEARS

    def test_収録している業種は固定条件と一致する(self, system_data: SystemData) -> None:
        # 料率は year で一意に引いており business_type では引かない。だからこそ、収録データの業種が
        # 固定条件とずれていないことをここで担保する。業種を増やすならローダの持ち方から変える。
        assert {r.business_type for r in system_data.workers_accident.values()} == {DEFAULT_CONDITIONS.business_type}

    def test_改定は4月1日でデータ上の年とそのまま対応する(self, system_data: SystemData) -> None:
        # 労災保険率の改定はいずれも 4 月 1 日施行で、基準日（その年の 4 月 1 日）と一致する。
        # 平成元年 6 → 平成13年 5.5 → 平成15年 5 → 平成18年 4.5 → 平成21年 3（以後据置）。
        rates = {y: system_data.workers_accident[y].rate for y in system_data.workers_accident}
        changes = {y: rates[y] for y in sorted(rates) if y == 1995 or rates[y] != rates[y - 1]}

        assert changes == {
            1995: Decimal("0.006"),
            2001: Decimal("0.0055"),
            2003: Decimal("0.005"),
            2006: Decimal("0.0045"),
            2009: Decimal("0.003"),
        }

    def test_2009年以降は3パーミルで据え置かれている(self, system_data: SystemData) -> None:
        assert {system_data.workers_accident[y].rate for y in range(2009, 2026)} == {Decimal("0.003")}


class TestChildCareSupportLevy:
    """子ども・子育て支援金は 2026 年 4 月に始まる（#10）。

    名前の似た拠出金（事業主が全額負担・厚生年金の標準報酬月額）とは別制度で、
    こちらは**労使折半なので本人負担が発生する**。
    """

    def test_2026年から始まり2025年以前には行がない(self, system_data: SystemData) -> None:
        assert sorted(system_data.child_care_support) == [y for y in EXPECTED_YEARS if y >= 2026]

    def test_2026年度は0_23パーセントの労使折半(self, system_data: SystemData) -> None:
        levy = system_data.child_care_support[2026]

        assert (levy.total_rate, levy.employee_share) == (Decimal("0.0023"), Decimal("0.5"))

    def test_拠出金とは別の制度として持つ(self, system_data: SystemData) -> None:
        # 賦課標準（支援金＝健康保険 / 拠出金＝厚生年金）も負担割合（折半 / 事業主全額）も違う。
        assert system_data.child_care_support[2026].total_rate != system_data.child_care_contribution[2026].rate

    def test_支援金がない年は制度データにも現れない(self, system_data: SystemData) -> None:
        assert system_data.for_year(2025).child_care_support is None
        assert system_data.for_year(2026).child_care_support is not None


class TestYear2026:
    """令和8年度税制改正（#10）。課税最低限が 178 万円へ引き上げられる。"""

    def test_給与所得控除の最低保障は74万円(self, system_data: SystemData) -> None:
        # 2025 年分は最低保障 65 万円が給与収入 190 万円まで、2026 年分は 74 万円が 219.1 万円まで効く。
        assert calculate_salary_income_deduction(system_data.salary_deduction[2025], 1_800_000) == 650_000
        assert calculate_salary_income_deduction(system_data.salary_deduction[2026], 1_800_000) == 740_000
        # 2025 年分は 190 万円を超えると速算表（30% + 8 万円）に移るが、2026 年分は 74 万円が続く。
        assert calculate_salary_income_deduction(system_data.salary_deduction[2025], 2_000_000) == 680_000
        assert calculate_salary_income_deduction(system_data.salary_deduction[2026], 2_000_000) == 740_000

    def test_基礎控除は所得税だけ引き上げられ住民税は据置き(self, system_data: SystemData) -> None:
        rows = system_data.basic_deduction[2026]
        top = find_basic_deduction(rows, 1_000_000)

        assert top.income_tax == 1_040_000  # 95 万円 → 104 万円
        assert top.resident_tax == 430_000  # 据置き（大綱の地方税に基礎控除の引上げなし）

    def test_課税最低限は178万円になる(self, system_data: SystemData) -> None:
        # 給与所得控除 74 万円 + 基礎控除 104 万円 = 178 万円。
        brackets = system_data.salary_deduction[2026]
        deduction = calculate_salary_income_deduction(brackets, 1_780_000)
        basic = find_basic_deduction(system_data.basic_deduction[2026], 1_780_000 - deduction)

        assert deduction + basic.income_tax == 1_780_000

    def test_住民税は令和9年度分で改正がない(self, system_data: SystemData) -> None:
        assert system_data.resident_tax_per_capita[2026].per_capita == 5_000
        assert [b.rate for b in system_data.resident_tax_brackets[2026]] == [Decimal("0.10")]
        assert [a.difference for a in system_data.resident_tax_adjustments[2026]] == [50_000]


class TestResidentTaxExemption:
    """住民税の非課税限度額（#11）。東京都特別区は 1 級地・単身で加算額なし。"""

    def test_対象期間の全年が欠けなく収録されている(self, system_data: SystemData) -> None:
        assert sorted({year for year, _ in system_data.resident_tax_exemption}) == RECORDED_YEARS

    def test_全年に3つの級地区分がある(self, system_data: SystemData) -> None:
        by_year: dict[int, set[int]] = {}
        for year, area_grade in system_data.resident_tax_exemption:
            by_year.setdefault(year, set()).add(area_grade)

        assert all(grades == {1, 2, 3} for grades in by_year.values())

    def test_令和3年度分から35万円が45万円になる(self, system_data: SystemData) -> None:
        # 給与所得控除の 10 万円引下げに伴う振替。年 N の行は年度 N+1 なので 2020 年から。
        assert system_data.exemption_for(2019, 1).per_capita_limit == 350_000
        assert system_data.exemption_for(2020, 1).per_capita_limit == 450_000

    def test_級地の率は基本額にだけ掛かり10万円には掛からない(self, system_data: SystemData) -> None:
        # 施行令 47 条の 3「乗じて得た金額に、十万円を加算」。(35万+10万)×率 ではない。
        limits = {grade: system_data.exemption_for(2026, grade).per_capita_limit for grade in (1, 2, 3)}

        assert limits == {1: 450_000, 2: 415_000, 3: 380_000}

    def test_所得割の限度額は級地で変わらない(self, system_data: SystemData) -> None:
        # 地方税法附則第 3 条の 3 が 35 万円と直接定めており、級地の率も条例も入らない。
        levy_limits = {system_data.exemption_for(2026, grade).income_levy_limit for grade in (1, 2, 3)}

        assert levy_limits == {450_000}

    def test_収録にない級地はValueErrorになる(self, system_data: SystemData) -> None:
        with pytest.raises(ValueError, match="2026 年・4 級地の住民税の非課税限度額が未収録"):
            system_data.exemption_for(2026, 4)

    def test_合計所得ベースなので給与収入の非課税ラインは年で動く(self, system_data: SystemData) -> None:
        # 限度額は合計所得金額で持つため、給与所得控除が変われば給与収入ベースのラインも動く。
        # 給与収入ライン = 非課税限度額 + その年の給与所得控除の最低保障。
        lines = {}
        for year in (2019, 2020, 2025, 2026):
            system = system_data.for_year(year)
            limit = system.resident_tax_exemption.per_capita_limit
            # 限度額ちょうどになる給与収入を探す（1 万円刻みで十分）。
            for income in range(900_000, 1_400_000, 10_000):
                if income - calculate_salary_income_deduction(system.salary_deduction, income) > limit:
                    lines[year] = income - 10_000
                    break

        assert lines == {2019: 1_000_000, 2020: 1_000_000, 2025: 1_100_000, 2026: 1_190_000}


class TestLongTermCare:
    """介護保険料率（40〜64 歳・全国一律）。制度創設は 2000 年 4 月（#29）。"""

    def test_2000年から収録され1999年以前には行がない(self, system_data: SystemData) -> None:
        assert sorted(system_data.long_term_care) == [y for y in EXPECTED_YEARS if y >= 2000]

    def test_2000年以降のすべての収録年に行がある(self, system_data: SystemData) -> None:
        # 行がない年は「制度前」として 0 円になる。年を足したときに料率を入れ忘れると
        # 40 歳以上の計算が黙って 0 になるため、ここで検出する。
        missing = [y for y in EXPECTED_YEARS if y >= 2000 and y not in system_data.long_term_care]

        assert not missing, f"介護保険料率が未収録の年: {missing}"

    def test_全年で労使折半(self, system_data: SystemData) -> None:
        assert {r.employee_share for r in system_data.long_term_care.values()} == {Decimal("0.5")}

    def test_制度創設時は0_6パーセントで総報酬制導入時に下がる(self, system_data: SystemData) -> None:
        # 2003 年の総報酬制導入で賦課対象に賞与が加わり率が下がる。
        # 健康保険 8.5%→8.2%・厚生年金 17.35%→13.58% と同じ動き。
        rates = {y: system_data.long_term_care[y].total_rate for y in (2000, 2001, 2002, 2003)}

        assert rates == {
            2000: Decimal("0.0060"),
            2001: Decimal("0.0109"),
            2002: Decimal("0.0107"),
            2003: Decimal("0.0089"),
        }

    def test_据置きの年も行がある(self, system_data: SystemData) -> None:
        # 協会けんぽの変遷表では改定のない年が空欄になる。前年の率で埋めてある。
        for year, previous in ((2007, 2006), (2013, 2012), (2016, 2015)):
            assert system_data.long_term_care[year].total_rate == system_data.long_term_care[previous].total_rate


class TestYear2027:
    """2027 年の先行収録（#46 所得税 / #47 住民税）。

    税は法令が確定しているので先に入れてある。所得税の 3 テーブルは条文が
    「令和八年分及び令和九年分」と 2 年をまとめて指定しているため令和 8 年分と同じ値。
    住民税も令和 9 年度分から改正がない。
    """

    def test_税だけが2027年を持ち社会保険は公表待ち(self, system_data: SystemData) -> None:
        # 税（所得税・住民税）は法令が確定しているので先に入れてある。
        # 社会保険の料率は公表待ち（#42〜#45）。
        ahead = {
            "salary_deduction": 2027 in system_data.salary_deduction,
            "basic_deduction": 2027 in system_data.basic_deduction,
            "income_tax_brackets": 2027 in system_data.income_tax_brackets,
            "special_income_tax": 2027 in system_data.special_income_tax,
            "resident_tax_brackets": 2027 in system_data.resident_tax_brackets,
            "resident_tax_per_capita": 2027 in system_data.resident_tax_per_capita,
            "resident_tax_adjustments": 2027 in system_data.resident_tax_adjustments,
            "resident_tax_exemption": any(y == 2027 for y, _ in system_data.resident_tax_exemption),
            "health_insurance": any(y == 2027 for y, _ in system_data.health_insurance),
            "pension": 2027 in system_data.pension,
            "employment_insurance": 2027 in system_data.employment_insurance,
            "workers_accident": 2027 in system_data.workers_accident,
            "child_care_contribution": 2027 in system_data.child_care_contribution,
        }

        assert ahead == {
            "salary_deduction": True,
            "basic_deduction": True,
            "income_tax_brackets": True,
            "special_income_tax": True,
            "resident_tax_brackets": True,
            "resident_tax_per_capita": True,
            "resident_tax_adjustments": True,
            "resident_tax_exemption": True,
            "health_insurance": False,
            "pension": False,
            "employment_insurance": False,
            "workers_accident": False,
            "child_care_contribution": False,
        }

    def test_2027年は生成データセットに出ない(self, system_data: SystemData) -> None:
        # available_years は全必須テーブルの積集合。1 つでも欠ければ出力されない。
        assert 2027 not in system_data.available_years

    @pytest.mark.parametrize("table", ["salary_deduction", "basic_deduction", "income_tax_brackets"])
    def test_令和9年分は令和8年分と同じ値になる(self, system_data: SystemData, table: str) -> None:
        rows: dict[int, list[Any]] = getattr(system_data, table)

        def values(year: int) -> list[str]:
            # upper_bound に None（上限なし）が混ざるので文字列にしてから並べる。
            return sorted(
                repr([v for k, v in row.model_dump().items() if k not in ("year", "source")]) for row in rows[year]
            )

        assert values(2027) == values(2026)

    def test_住民税も令和9年度分と同じ値になる(self, system_data: SystemData) -> None:
        # 均等割・所得割の税率・調整控除・非課税限度額のいずれも改正がない。
        per_capita = system_data.resident_tax_per_capita
        assert per_capita[2027].per_capita == per_capita[2026].per_capita
        assert [(b.rate, b.deduction) for b in system_data.resident_tax_brackets[2027]] == [
            (b.rate, b.deduction) for b in system_data.resident_tax_brackets[2026]
        ]
        assert [a.difference for a in system_data.resident_tax_adjustments[2027]] == [
            a.difference for a in system_data.resident_tax_adjustments[2026]
        ]
        assert {
            grade: (e.per_capita_limit, e.income_levy_limit)
            for (year, grade), e in system_data.resident_tax_exemption.items()
            if year == 2027
        } == {1: (450_000, 450_000), 2: (415_000, 450_000), 3: (380_000, 450_000)}

    def test_令和9年分にも階段特例がある(self, system_data: SystemData) -> None:
        # 措置法 29 条の 4 第 2 項は令和 8 年で終わらない。上限が 1.0 の行が特例の目印。
        step_rates = [b.rate for b in system_data.salary_deduction[2027] if b.rate == 1]

        assert len(step_rates) == 3


class TestExemptionSource:
    """`resident_tax_exemption.csv` の出典に書いた式が値と合っているか。

    出典は空でないことしか機械的に検査できないため、式を書き足すと値と食い違いやすい。
    実際に「基本額 35 万円 × 率 ＋ 10 万円」を全年に書いてしまい、10 万円の加算が無い
    1995〜2019 年の行と矛盾した。
    """

    RATES = {1: Decimal("1.0"), 2: Decimal("0.9"), 3: Decimal("0.8")}

    def test_出典の式どおりに値が計算できる(self, system_data: SystemData) -> None:
        mismatched = []
        for (year, area_grade), row in sorted(system_data.resident_tax_exemption.items()):
            # 出典が「＋10万円」と書いているかどうかで期待値を切り替える。
            addition = 100_000 if "＋10万円" in row.source else 0
            expected = int(Decimal(350_000) * self.RATES[area_grade]) + addition
            if row.per_capita_limit != expected:
                mismatched.append(
                    f"{year}年{area_grade}級地: 出典の式なら {expected:,} だが値は {row.per_capita_limit:,}"
                )

        assert not mismatched, mismatched

    def test_10万円の加算は2020年から書かれている(self, system_data: SystemData) -> None:
        # 令和 3 年度分（データ上の 2020 年）から。それ以前に書いてあったら誤り。
        with_addition = {
            year for (year, _), row in system_data.resident_tax_exemption.items() if "＋10万円" in row.source
        }

        assert with_addition == {year for year in RECORDED_YEARS if year >= 2020}

    def test_総務省の級地別の例は令和3年度分以降にだけ引く(self, system_data: SystemData) -> None:
        # p12 の 100 / 96.5 / 93.0 万円は令和 3 年度分の値。1995〜2019 年の行に引いてはいけない。
        cited = {year for (year, _), row in system_data.resident_tax_exemption.items() if "96.5万円" in row.source}

        assert cited == {year for year in RECORDED_YEARS if year >= 2020}


class TestBonusSystem:
    """賞与の制度データ（`standard_bonus_limit.csv` / `special_bonus_premium.csv`）。"""

    def test_2003年を境に上限と特別保険料が入れ替わる(self, system_data: SystemData) -> None:
        for year in EXPECTED_YEARS:
            system = system_data.for_year(year)
            has_limit = system.health_bonus_limit is not None
            has_special = system.health_special_premium is not None

            assert has_limit == (year >= 2003), f"{year} 年の標準賞与額の上限"
            assert has_special == (year < 2003), f"{year} 年の特別保険料"

    def test_同じ年と制度が重複しているとValueErrorになる(self, tmp_path: Path) -> None:
        raw_dir = tmp_path / "raw"
        shutil.copytree(Path("data/raw"), raw_dir)
        target = raw_dir / "standard_bonus_limit.csv"
        lines = target.read_text(encoding="utf-8").splitlines()
        duplicated = next(line for line in lines if line.startswith("2025,pension,"))
        target.write_text("\n".join([*lines, duplicated]) + "\n", encoding="utf-8")

        with pytest.raises(ValueError, match="2025 年・pension のレコードが重複している"):
            load_system_data(raw_dir)

    def test_年の行が丸ごと無いとValueErrorになる(self, tmp_path: Path) -> None:
        # 賞与なしで計算する限り気付けないので、`for_year` の時点で弾く。
        raw_dir = tmp_path / "raw"
        shutil.copytree(Path("data/raw"), raw_dir)
        target = raw_dir / "standard_bonus_limit.csv"
        lines = target.read_text(encoding="utf-8").splitlines()
        target.write_text("\n".join(line for line in lines if not line.startswith("2025,")) + "\n", encoding="utf-8")

        with pytest.raises(ValueError, match="2025 年の health に標準賞与額の上限も特別保険料もない"):
            load_system_data(raw_dir).for_year(2025)

    def test_上限と特別保険料が同じ年にあるとValueErrorになる(self, tmp_path: Path) -> None:
        raw_dir = tmp_path / "raw"
        shutil.copytree(Path("data/raw"), raw_dir)
        target = raw_dir / "special_bonus_premium.csv"
        lines = target.read_text(encoding="utf-8").splitlines()
        added = [line.replace("2002,", "2025,", 1) for line in lines if line.startswith("2002,")]
        target.write_text("\n".join([*lines, *added]) + "\n", encoding="utf-8")

        with pytest.raises(ValueError, match="2025 年の health に標準賞与額の上限と特別保険料の両方がある"):
            load_system_data(raw_dir).for_year(2025)

    def test_健康保険と厚生年金で制度が食い違うとValueErrorになる(self, tmp_path: Path) -> None:
        # 健保は総報酬制・厚年は特別保険料、という年は存在しない（境目は 2003 年 4 月で共通）。
        raw_dir = tmp_path / "raw"
        shutil.copytree(Path("data/raw"), raw_dir)
        limits = raw_dir / "standard_bonus_limit.csv"
        lines = limits.read_text(encoding="utf-8").splitlines()
        limits.write_text(
            "\n".join(line for line in lines if not line.startswith("2025,pension,")) + "\n", encoding="utf-8"
        )
        premiums = raw_dir / "special_bonus_premium.csv"
        old = premiums.read_text(encoding="utf-8").splitlines()
        moved = next(line for line in old if line.startswith("2002,pension,")).replace("2002,", "2025,", 1)
        premiums.write_text("\n".join([*old, moved]) + "\n", encoding="utf-8")

        with pytest.raises(ValueError, match="2025 年の標準賞与額の上限が健康保険と厚生年金の片方にしかない"):
            load_system_data(raw_dir).for_year(2025)
