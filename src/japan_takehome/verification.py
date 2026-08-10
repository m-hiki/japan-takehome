"""検算ベクトル（`docs/verification.md`）を生成する。

仕様書の検算例を手で書くと、実装を直したときに数値だけが古いまま残る。**実際の計算関数を
呼んで Markdown を組み立て**、`make verify-generated` が乖離を差分として検出できるようにする。

各ステップの値は再合成した結果が `calculate_burden` の出力と一致することを確かめてから
書き出す。一致しなければ生成が失敗するので、表と実装がずれた状態では commit できない。
"""

from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from japan_takehome.calculators import reduction as reduction_module
from japan_takehome.calculators.brackets import find_by_upper_bound
from japan_takehome.calculators.income_tax import apply_brackets, calculate_surtax, find_basic_deduction
from japan_takehome.calculators.resident_tax import (
    calculate_adjustment_deduction,
    calculate_income_levy,
    is_exempt,
    is_income_levy_exempt,
)
from japan_takehome.calculators.rounding import floor_to
from japan_takehome.calculators.social_insurance import (
    calculate_bonus_premium,
    special_bonus_amounts,
    standard_bonus_amounts,
)
from japan_takehome.calculators.takehome import calculate_burden
from japan_takehome.configs.log import logger
from japan_takehome.loaders.raw import SystemData, load_system_data
from japan_takehome.models.conditions import DEFAULT_CONDITIONS, TARGET_INCOMES
from japan_takehome.models.result import BurdenRow
from japan_takehome.models.system import ChildCareSupportLevy, LongTermCareRate, YearSystem
from japan_takehome.pipeline import resolve_target_years


@dataclass(frozen=True)
class Case:
    """検算ベクトル 1 件。

    `focus` はこの例で確認できる分岐、`area_grade` は生活保護基準の級地区分（既定は
    東京都特別区の 1）。級地は住民税の均等割の非課税限度額にだけ効く。
    """

    year: int
    income: int
    focus: str
    area_grade: int = 1
    bonuses: tuple[int, ...] = ()
    """賞与額の並び（1 要素が同じ月に受けた賞与の合計）。空なら賞与なし。"""


CASES: tuple[Case, ...] = (
    Case(1995, 5_000_000, "税源移譲前（住民税の所得割が 3 段階）・調整控除なし・復興特別所得税なし"),
    Case(1999, 5_000_000, "定率減税（定率方式・上限あり）が所得税と住民税の両方にかかる"),
    Case(2003, 5_000_000, "総報酬制の導入で健康保険・厚生年金の月額料率が下がった年"),
    Case(2024, 5_000_000, "定額減税（定額方式）"),
    Case(2025, 5_000_000, "現行制度の基本形"),
    Case(2026, 1_000_000, "住民税が全額非課税になる帯（合計所得金額が非課税限度額以下）・最低等級"),
    Case(2026, 1_200_000, "均等割のみ課税の帯（所得割が 0 でも均等割は残る）・子ども・子育て支援金"),
    Case(2026, 20_000_000, "標準報酬月額が健康保険・厚生年金とも最高等級で頭打ち（上限額が両者で違う）"),
    Case(
        2019,
        1_000_000,
        "2 級地では均等割だけが課される（均等割の限度額は超えたが所得割の限度額は超えていない帯）",
        area_grade=2,
    ),
    Case(
        2001,
        6_000_000,
        "総報酬制より前の賞与（特別保険料 千分の十）。健康保険は本人分の 5 分の 2 が免除され"
        "本人 千分の三・事業主 千分の五になる。介護保険料と拠出金は賞与に乗らない",
        bonuses=(1_000_000,),
    ),
    Case(
        2019,
        12_264_000,
        "賞与を年 1 回で受けた場合。厚生年金の上限は支給月ごとなので 150 万円で頭打ちになる"
        "（同額を 2 回に分ければ各回が上限まで使えて 300 万円が賦課対象になる）",
        bonuses=(4_500_000,),
    ),
    Case(
        2025,
        6_500_000,
        "賞与を夏・冬の 2 回で受けた場合。健康保険の上限は年度累計 573 万円で届かず、"
        "厚生年金の上限は支給月ごと 150 万円でこれも届かない（上限が効かない普通の帯）",
        bonuses=(750_000, 750_000),
    ),
    Case(
        2026,
        26_200_000,
        "基礎控除が逓減する帯（合計所得 2,400 万円超で 48 万 → 32 万 → 16 万 → 0）。"
        "各区分の幅は年収にして 50 万円しかなく、年収帯を増やしても `TARGET_INCOMES` では通らない",
    ),
    Case(
        2007,
        15_000_000,
        "健康保険の上限が年度累計（540 万円）で実際に切り落とす帯。1 回目で 300 万円使い、"
        "2 回目は残り 240 万円しか賦課対象にならない（厚生年金は支給月ごと 150 万円で毎回頭打ち）",
        bonuses=(3_000_000, 3_000_000),
    ),
)
"""検算ベクトルに載せる組み合わせ。**それぞれ違う分岐を通る**ものを選んである。"""


@dataclass(frozen=True)
class Step:
    """検算表の 1 行。"""

    item: str
    formula: str
    value: str


def _yen(amount: int) -> str:
    return f"{amount:,}"


def _minus(amount: int) -> str:
    """控除額の表示。0 のときに `−0` と出さない。"""
    return f"−{_yen(amount)}" if amount else "0"


def _rate(value: Decimal) -> str:
    """料率を百分率の文字列にする（`0.0991` → `9.91%`）。"""
    return f"{(value * 100).normalize():f}%"


def _exact(value: Decimal) -> str:
    """十進のまま桁を落とさずに出す（丸めない）。末尾の 0 だけ落とす。"""
    return f"{value.normalize():f}"


class _SharedBaseLevy(NamedTuple):
    """健康保険の賦課標準（標準報酬月額・標準賞与額）に相乗りする制度 1 つ分。

    率の持ち方が同じなので、介護保険料と子ども・子育て支援金を同じ形で扱える。
    """

    label: str
    rate: LongTermCareRate | ChildCareSupportLevy
    annual_premium: int
    """`BurdenRow` に載っている年額（月額分＋賞与分）。"""


def _shared_base_levies(system: YearSystem, row: BurdenRow) -> Iterator[_SharedBaseLevy]:
    """上乗せ制度を、表に出す順で返す。

    介護保険料はこの検算ベクトルの条件（40 歳未満）では 0 になるため、`row` の値で出す・
    出さないを決める（`Conditions` をここまで引き回さずに済ませる）。
    """
    if row.long_term_care_insurance and system.long_term_care is not None:
        yield _SharedBaseLevy("介護保険料", system.long_term_care, row.long_term_care_insurance)
    if system.child_care_support is not None:
        yield _SharedBaseLevy("子ども・子育て支援金", system.child_care_support, row.child_care_support)


def _bonus_steps(system: YearSystem, row: BurdenRow, bonuses: tuple[int, ...]) -> Iterator[Step]:
    """賞与に係る保険料の内訳。2003 年の総報酬制を境に賦課の仕組みが変わる。

    上限の当たり方が支給ごとに違うため、支給 1 回ずつを行にする。
    """
    listed = " + ".join(_yen(bonus) for bonus in bonuses)
    yield Step("賞与", "支給ごとの額（同じ月の分は合算済み）", listed)

    if system.health_bonus_limit is not None and system.pension_bonus_limit is not None:
        health_base = standard_bonus_amounts(bonuses, system.health_bonus_limit)
        pension_base = standard_bonus_amounts(bonuses, system.pension_bonus_limit)
        for scheme, limit, amounts, rate in (
            ("健康保険", system.health_bonus_limit, health_base, system.health_insurance),
            ("厚生年金", system.pension_bonus_limit, pension_base, system.pension),
        ):
            unit = "支給月ごと" if limit.limit_type == "monthly" else "年度累計"
            yield Step(
                f"標準賞与額（{scheme}）",
                f"floor_1000(賞与) に上限 {_yen(limit.limit)}（{unit}）を適用",
                " + ".join(_yen(amount) for amount in amounts),
            )
            yield Step(
                f"賞与の保険料（{scheme}）",
                f"Σ round(標準賞与額 × {_rate(rate.total_rate)} × {rate.employee_share})",
                _yen(calculate_bonus_premium(amounts, rate.total_rate * rate.employee_share)),
            )
        # 介護保険料と子ども・子育て支援金は健康保険の標準賞与額に掛かるので、上限も健康保険に従う。
        for levy in _shared_base_levies(system, row):
            yield Step(
                f"賞与の保険料（{levy.label}）",
                f"Σ round(標準賞与額（健康保険） × {_rate(levy.rate.total_rate)} × {levy.rate.employee_share})",
                _yen(calculate_bonus_premium(health_base, levy.rate.total_rate * levy.rate.employee_share)),
            )
    elif system.health_special_premium is not None and system.pension_special_premium is not None:
        amounts = special_bonus_amounts(bonuses)
        yield Step(
            "特別保険料の賦課標準", "floor_100(賞与)（上限なし）", " + ".join(_yen(amount) for amount in amounts)
        )
        for scheme, premium in (
            ("健康保険", system.health_special_premium),
            ("厚生年金", system.pension_special_premium),
        ):
            yield Step(
                f"賞与の保険料（{scheme}）",
                f"Σ round(賦課標準 × {_rate(premium.employee_rate)})",
                _yen(calculate_bonus_premium(amounts, premium.employee_rate)),
            )
    else:
        # ここに来ると健康保険・厚生年金の行が黙って表から消える。計算側（`calculate_burden`）は
        # 同じ条件で ValueError にするので、表だけが静かに不完全になるのを防ぐ。
        raise ValueError(f"{system.year} 年は賞与の制度データが未収録である")

    yield Step(
        "賞与の保険料（雇用保険）",
        f"Σ round(賞与 × {_rate(system.employment_insurance.employee_rate)})（賃金総額なので上限なし）",
        _yen(calculate_bonus_premium(bonuses, system.employment_insurance.employee_rate)),
    )


def _social_insurance_steps(system: YearSystem, row: BurdenRow, bonuses: tuple[int, ...] = ()) -> Iterator[Step]:
    health = system.health_insurance
    pension = system.pension
    employment = system.employment_insurance
    standard_health = _yen(row.standard_remuneration_health)
    if bonuses:
        yield Step(
            "月収",
            f"({_yen(row.annual_income)} − {_yen(sum(bonuses))}) ÷ 12（円未満切捨て）",
            _yen(row.monthly_income),
        )
    else:
        yield Step("月収", f"{_yen(row.annual_income)} ÷ 12（円未満切捨て）", _yen(row.monthly_income))
    yield Step("標準報酬月額（健康保険）", "月収を等級表に当てはめる", standard_health)
    yield Step("標準報酬月額（厚生年金）", "月収を等級表に当てはめる", _yen(row.standard_remuneration_pension))
    if bonuses:
        yield from _bonus_steps(system, row, bonuses)

    def _with_bonus(scheme: str) -> str:
        """賞与ありのとき、月額分の式に賞与分を足したことを示す。"""
        return f" + 賞与の保険料（{scheme}）" if bonuses else ""

    yield Step(
        f"健康保険料（{health.prefecture}）",
        f"round({standard_health} × {_rate(health.total_rate)} × {health.employee_share}) × 12"
        f"{_with_bonus('健康保険')}",
        _yen(row.health_insurance),
    )
    yield Step(
        "厚生年金保険料",
        f"round({_yen(row.standard_remuneration_pension)} × {_rate(pension.total_rate)}"
        f" × {pension.employee_share}) × 12{_with_bonus('厚生年金')}",
        _yen(row.pension_insurance),
    )
    yield Step(
        "雇用保険料",
        f"round({_yen(row.monthly_income)} × {_rate(employment.employee_rate)}) × 12{_with_bonus('雇用保険')}",
        _yen(row.employment_insurance),
    )
    # 健康保険の標準報酬月額に上乗せされる制度。介護保険料は 40 歳以上の条件でだけ 0 でなくなる。
    for levy in _shared_base_levies(system, row):
        yield Step(
            levy.label,
            f"round({standard_health} × {_rate(levy.rate.total_rate)} × {levy.rate.employee_share}) × 12"
            f"{_with_bonus(levy.label)}",
            _yen(levy.annual_premium),
        )
    yield Step("社会保険合計", "上記の合計（社会保険料控除の額）", _yen(row.social_insurance_total))
    # 表に出した行だけで合計を再合成できることを確かめる。行の取りこぼし（賞与分を足したのに
    # 式に現れない、制度の行そのものが無い）は表を読む別実装からは検出できないため、ここで弾く。
    _check(
        "社会保険合計",
        row.social_insurance_total,
        row.health_insurance
        + row.pension_insurance
        + row.employment_insurance
        + row.long_term_care_insurance
        + row.child_care_support,
    )


def _income_tax_steps(system: YearSystem, row: BurdenRow, total_income: int) -> Iterator[Step]:
    salary_bracket = find_by_upper_bound(system.salary_deduction, row.annual_income, "給与所得控除の速算表")
    basic = find_basic_deduction(system.basic_deduction, total_income)
    gross_tax = apply_brackets(system.income_tax_brackets, row.taxable_income_for_income_tax)
    base_tax = reduction_module.apply(gross_tax, system.income_tax_reduction)
    surtax = calculate_surtax(system.special_income_tax, base_tax)

    yield Step(
        "給与所得控除",
        f"floor({_yen(row.annual_income)} × {_rate(salary_bracket.rate)} + {_yen(salary_bracket.addition)})",
        _yen(row.salary_income_deduction),
    )
    yield Step(
        "合計所得金額",
        f"{_yen(row.annual_income)} − {_yen(row.salary_income_deduction)}",
        _yen(total_income),
    )
    yield Step("基礎控除（所得税）", "合計所得金額に対応する区分", _yen(basic.income_tax))
    _check("基礎控除（所得税）", row.basic_deduction_income_tax, basic.income_tax)
    yield Step(
        "課税所得（所得税）",
        f"floor_1000({_yen(row.annual_income)} − {_yen(row.salary_income_deduction)}"
        f" − {_yen(row.social_insurance_total)} − {_yen(basic.income_tax)})",
        _yen(row.taxable_income_for_income_tax),
    )
    tax_bracket = find_by_upper_bound(system.income_tax_brackets, row.taxable_income_for_income_tax, "所得税の速算表")
    yield Step(
        "算出税額",
        f"floor({_yen(row.taxable_income_for_income_tax)} × {_rate(tax_bracket.rate)} − {_yen(tax_bracket.deduction)})",
        _yen(gross_tax),
    )
    if system.income_tax_reduction is not None:
        yield Step(
            f"減税（{system.income_tax_reduction.name}）",
            _reduction_formula(system.income_tax_reduction.rate, system.income_tax_reduction.cap, gross_tax),
            _minus(gross_tax - base_tax),
        )
        yield Step("基準所得税額", f"{_yen(gross_tax)} − {_yen(gross_tax - base_tax)}", _yen(base_tax))
    rates = sorted(system.special_income_tax, key=lambda r: r.name)
    if not rates:
        pass  # 2012 年以前は付加税が無い。
    elif len(rates) == 1:
        yield Step(rates[0].name, f"floor({_yen(base_tax)} × {_rate(rates[0].rate)})", _yen(surtax))
    else:
        # 率ごとには丸めない（合計してから円未満切捨て）ので、内訳は端数を残したまま見せる。
        for rate in rates:
            yield Step(rate.name, f"{_yen(base_tax)} × {_rate(rate.rate)}", _exact(Decimal(base_tax) * rate.rate))
        yield Step("付加税の合計", "内訳を合計してから円未満切捨て", _yen(surtax))
    yield Step("所得税", f"floor_100({_yen(base_tax)} + {_yen(surtax)})", _yen(row.income_tax))
    _check("所得税", row.income_tax, floor_to(base_tax + surtax, 100))


def _resident_tax_steps(system: YearSystem, row: BurdenRow, total_income: int) -> Iterator[Step]:
    basic = find_basic_deduction(system.basic_deduction, total_income)
    # 出力列の照合は非課税判定より前に済ませる。非課税の行は表に基礎控除が現れないまま
    # 早期 return するため、後ろに置くと 1 度も照合されない列が出てしまう。
    _check("基礎控除（住民税）", row.basic_deduction_resident_tax, basic.resident_tax)
    exemption = system.resident_tax_exemption
    taxable = row.taxable_income_for_resident_tax
    levy = calculate_income_levy(system.resident_tax_brackets, taxable)
    adjustment = calculate_adjustment_deduction(system.resident_tax_adjustments, taxable)
    after_adjustment = max(levy - adjustment, 0)
    after_reduction = reduction_module.apply(after_adjustment, system.resident_tax_reduction)
    per_capita = system.resident_tax_per_capita.per_capita

    verdict = "非課税（以下）" if is_exempt(exemption, total_income) else "課税（超）"
    yield Step(
        f"均等割の非課税限度額の判定（{exemption.area_grade} 級地）",
        f"合計所得金額 {_yen(total_income)} と限度額 {_yen(exemption.per_capita_limit)} を比べる",
        verdict,
    )
    if is_exempt(exemption, total_income):
        yield Step("住民税", "均等割も所得割も課さない", "0")
        _check("住民税", row.resident_tax, 0)
        return
    yield Step(
        "所得割の非課税限度額の判定",
        f"合計所得金額 {_yen(total_income)} と限度額 {_yen(exemption.income_levy_limit)} を比べる"
        "（級地による差はない）",
        "非課税（以下）" if is_income_levy_exempt(exemption, total_income) else "課税（超）",
    )
    if is_income_levy_exempt(exemption, total_income):
        yield Step("住民税", f"均等割のみ {_yen(per_capita)}", _yen(row.resident_tax))
        _check("住民税", row.resident_tax, per_capita)
        return

    yield Step("基礎控除（住民税）", "所得税とは別の額", _yen(basic.resident_tax))
    yield Step(
        "課税所得（住民税）",
        f"floor_1000({_yen(row.annual_income)} − {_yen(row.salary_income_deduction)}"
        f" − {_yen(row.social_insurance_total)} − {_yen(basic.resident_tax)})",
        _yen(taxable),
    )
    if taxable > 0:
        bracket = find_by_upper_bound(system.resident_tax_brackets, taxable, "住民税の速算表")
        yield Step(
            "所得割（調整控除前）",
            f"floor({_yen(taxable)} × {_rate(bracket.rate)} − {_yen(bracket.deduction)})",
            _yen(levy),
        )
    else:
        yield Step("所得割（調整控除前）", "課税所得が 0 以下", "0")
    if system.resident_tax_adjustments:
        yield Step("調整控除", "人的控除差の合計をもとに算出", _minus(adjustment))
    if system.resident_tax_reduction is not None:
        yield Step(
            f"減税（{system.resident_tax_reduction.name}）",
            _reduction_formula(system.resident_tax_reduction.rate, system.resident_tax_reduction.cap, after_adjustment),
            _minus(after_adjustment - after_reduction),
        )
    yield Step("均等割", "定額（減税の対象外）", _yen(per_capita))
    yield Step("住民税", f"floor_100({_yen(after_reduction)}) + {_yen(per_capita)}", _yen(row.resident_tax))
    _check("住民税", row.resident_tax, floor_to(after_reduction, 100) + per_capita)


def _reduction_formula(rate: Decimal, cap: int, base: int) -> str:
    if rate:
        return f"min(floor({_yen(base)} × {_rate(rate)}), {_yen(cap)})"
    return "定額（税額が足りなければ税額が限度）"


def _check(label: str, from_row: int, from_table: int) -> None:
    """表から再合成した値が `calculate_burden` の出力と一致することを確かめる。

    引数は「実装が出した値」「表から組み立てた値」の順。`expected` / `actual` という名前だと
    どちらが実装側か読み取れず、呼び出しで取り違えやすいため役割で名付けている。
    """
    if from_row != from_table:
        raise ValueError(f"{label}の検算表が実装と一致しない: 実装 {from_row:,} / 表 {from_table:,}")


def _case_steps(system: YearSystem, row: BurdenRow, bonuses: tuple[int, ...] = ()) -> list[Step]:
    total_income = row.annual_income - row.salary_income_deduction
    steps = [
        *_social_insurance_steps(system, row, bonuses),
        *_income_tax_steps(system, row, total_income),
        *_resident_tax_steps(system, row, total_income),
        Step(
            "総負担額",
            f"{_yen(row.social_insurance_total)} + {_yen(row.income_tax)} + {_yen(row.resident_tax)}",
            _yen(row.total_burden),
        ),
        Step("手取り額", f"{_yen(row.annual_income)} − {_yen(row.total_burden)}", _yen(row.take_home)),
        Step(
            "実効負担率",
            f"{_yen(row.total_burden)} ÷ {_yen(row.annual_income)}",
            f"{row.effective_burden_rate:.2%}",
        ),
    ]
    return steps


PREAMBLE = """# 検算ベクトル

**このファイルは `make docs` が生成する。手で編集しない。**
数値は実際の計算関数（[`src/japan_takehome/calculators/`](../src/japan_takehome/calculators/)）を
呼んで作っているため、実装を直せばここも変わる。`make verify-generated` が乖離を検出する。

再実装の突き合わせに使う。式の意味は [`formulas.md`](./formulas.md)、
再実装の手順は [`reimplementation.md`](./reimplementation.md) を参照。

条件は Issue #1 の固定条件（東京都特別区・1 級地・協会けんぽ・40 歳未満・正社員・扶養なし・配偶者なし・賞与なし）。
見出しに級地や賞与が書いてあるものだけ、そのように読み替える。
`floor` は円未満切捨て、`floor_1000` は 1,000 円未満切捨て、`floor_100` は 100 円未満切捨て、
`round` は円未満四捨五入を表す。

**ここに載っているのは {count} 件だけで、網羅ではない。**全 {rows:,} 行の突き合わせには
[`data/generated/burden_table.csv`](../data/generated/burden_table.csv) を使う。
**賞与ありのケースは `burden_table.csv` に現れない**（生成データセットは賞与なし）ため、
別実装の突き合わせはここが唯一の手掛かりになる（[`bonus-calculation.md`](./bonus-calculation.md)）。
"""


def build_markdown(system_data: SystemData) -> str:
    """検算ベクトルの Markdown を組み立てる。"""
    # 行数は `burden_table.csv` の実際の行数と一致させる（生成側と同じ年の絞り込みを通す）。
    rows = len(resolve_target_years(system_data)) * len(TARGET_INCOMES)
    parts = [PREAMBLE.format(count=len(CASES), rows=rows)]
    for case in CASES:
        conditions = DEFAULT_CONDITIONS.model_copy(update={"area_grade": case.area_grade})
        system = system_data.for_year(case.year, conditions)
        row = calculate_burden(system, case.income, conditions, case.bonuses)
        suffix = "" if case.area_grade == 1 else f"・{case.area_grade} 級地"
        if case.bonuses:
            suffix += f"・賞与 {sum(case.bonuses) // 10_000:,} 万円を {len(case.bonuses)} 回"
        parts.append(f"\n## {case.year} 年・年収 {case.income // 10_000:,} 万円{suffix}\n\n")
        parts.append(f"{case.focus}。\n")
        parts.append("\n| 項目 | 計算 | 値 |\n|---|---|---|\n")
        steps = _case_steps(system, row, case.bonuses)
        parts.extend(f"| {step.item} | {step.formula} | {step.value} |\n" for step in steps)
    return "".join(parts)


def generate(raw_dir: Path, output_path: Path) -> int:
    """検算ベクトルを生成して書き出す。件数を返す。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(build_markdown(load_system_data(raw_dir)), encoding="utf-8")
    logger.info("生成: %s（%d 件）", output_path, len(CASES))
    return len(CASES)
