"""制度データを JSON へ書き出す（`data/generated/system.json`）。

手取りシミュレータのような**別実装**がフロントエンドから読むための形。整形をこのリポジトリ側に
置くのは、モデルや CSV の列を変えたときに向こうが黙って壊れるのを防ぐため
（`make ci` がこのファイルの再現性まで検証する）。

設計上の約束は 3 つ（`docs/json-schema.md` の «3 つの約束» と同じ）。

- **率は文字列**にする。`0.0991` を IEEE 754 の倍精度で読むと丸めが 1 円ずれる年が出る
- **金額は整数**。円で持ち、小数にしない
- **制度が存在しない年はキーごと無い**。`null` を置かない（介護保険の 1999 年以前など）

スキーマは `docs/json-schema.md`。
"""

import json
import tomllib
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from japan_takehome.configs.log import logger
from japan_takehome.loaders.raw import SystemData, load_system_data
from japan_takehome.models.conditions import DEFAULT_CONDITIONS, TARGET_INCOMES
from japan_takehome.models.system import Record, RemunerationTable, YearRecord

UNVERIFIED_MARKER = "【一次資料未確定】"
"""一次資料に到達できていない値の `source` に付ける印。ここを拾ってメタ情報に載せる。"""

SCHEMES = ("health", "pension")
"""標準報酬月額表の制度名。"""


def _rate(value: Decimal) -> str:
    """率は文字列で出す（十進として読ませるため）。"""
    return format(value, "f")


def _table_key(table: RemunerationTable) -> str:
    return str(table.valid_from)


def _grades(system_data: SystemData) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """等級表を `valid_from` で引ける形にする。

    年ごとに展開すると同じ表が 32 回複製されるため、表は 1 度だけ持ち、
    各年からは `health_grades` / `pension_grades` のキーで参照させる。
    """
    grades: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for scheme in SCHEMES:
        grades[scheme] = {
            _table_key(table): [
                {
                    "grade": grade.grade,
                    "standard_amount": grade.standard_amount,
                    "lower_bound": grade.lower_bound,
                    "upper_bound": grade.upper_bound,
                }
                for grade in system_data.expand(table)
            ]
            for table in sorted(system_data.remuneration_tables[scheme], key=lambda t: t.valid_from)
        }
    return grades


def _year_entry(system_data: SystemData, year: int) -> dict[str, Any]:
    """1 年分の制度パラメータ。**存在しない制度はキーを置かない。**"""
    entry: dict[str, Any] = {
        "health_insurance": {
            prefecture: {"total_rate": _rate(rate.total_rate), "employee_share": _rate(rate.employee_share)}
            for (row_year, prefecture), rate in sorted(system_data.health_insurance.items())
            if row_year == year
        },
        "pension": {
            "total_rate": _rate(system_data.pension[year].total_rate),
            "employee_share": _rate(system_data.pension[year].employee_share),
        },
        "employment_insurance": {
            "employee_rate": _rate(system_data.employment_insurance[year].employee_rate),
            "employer_rate": _rate(system_data.employment_insurance[year].employer_rate),
        },
        "workers_accident": {
            "business_type": system_data.workers_accident[year].business_type,
            "rate": _rate(system_data.workers_accident[year].rate),
        },
        "child_care_contribution": {
            "name": system_data.child_care_contribution[year].name,
            "rate": _rate(system_data.child_care_contribution[year].rate),
        },
        "health_grades": _table_key(system_data.table_for("health", year)),
        "pension_grades": _table_key(system_data.table_for("pension", year)),
        "salary_deduction": [
            {"upper_bound": b.upper_bound, "rate": _rate(b.rate), "addition": b.addition}
            for b in sorted(system_data.salary_deduction[year], key=_by_upper_bound)
        ],
        "basic_deduction": [
            {"upper_bound": b.upper_bound, "income_tax": b.income_tax, "resident_tax": b.resident_tax}
            for b in sorted(system_data.basic_deduction[year], key=_by_upper_bound)
        ],
        "income_tax_brackets": [
            {"upper_bound": b.upper_bound, "rate": _rate(b.rate), "deduction": b.deduction}
            for b in sorted(system_data.income_tax_brackets[year], key=_by_upper_bound)
        ],
        # 内訳（`prefectural_rate` / `municipal_rate`）は税源移譲以後の年にしか無い。
        # **キーは常に置き、値を null にする**（無い年を「読み落とした」と区別できるように）。
        "resident_tax_brackets": [
            {
                "upper_bound": b.upper_bound,
                "rate": _rate(b.rate),
                "deduction": b.deduction,
                "prefectural_rate": None if b.prefectural_rate is None else _rate(b.prefectural_rate),
                "municipal_rate": None if b.municipal_rate is None else _rate(b.municipal_rate),
            }
            for b in sorted(system_data.resident_tax_brackets[year], key=_by_upper_bound)
        ],
        "resident_tax_per_capita": system_data.resident_tax_per_capita[year].per_capita,
        # 均等割の内訳は全年そろっている。森林環境税は**国税**なので分けて持つ。
        "resident_tax_per_capita_breakdown": {
            "prefectural": system_data.resident_tax_per_capita[year].prefectural,
            "municipal": system_data.resident_tax_per_capita[year].municipal,
            "forest_environment": system_data.resident_tax_per_capita[year].forest_environment,
        },
        # 級地区分（1〜3）→ 限度額。均等割は級地で変わり、所得割は変わらない。
        "resident_tax_exemption": {
            str(grade): {
                "per_capita_limit": exemption.per_capita_limit,
                "income_levy_limit": exemption.income_levy_limit,
            }
            for (row_year, grade), exemption in sorted(system_data.resident_tax_exemption.items())
            if row_year == year
        },
        "resident_tax_adjustments": [
            {"deduction_type": a.deduction_type, "difference": a.difference}
            for a in sorted(system_data.resident_tax_adjustments.get(year, []), key=lambda a: a.deduction_type)
        ],
    }

    # 賞与の扱いは 2003 年 4 月の総報酬制で入れ替わる。どちらか一方のキーだけが現れる。
    bonus_limits = {
        scheme: limit
        for scheme in SCHEMES
        if (limit := system_data.standard_bonus_limit.get((year, scheme))) is not None
    }
    if bonus_limits:
        entry["standard_bonus_limit"] = {
            scheme: {"limit": limit.limit, "limit_type": limit.limit_type} for scheme, limit in bonus_limits.items()
        }
    special_bonuses = {
        scheme: premium
        for scheme in SCHEMES
        if (premium := system_data.special_bonus_premium.get((year, scheme))) is not None
    }
    if special_bonuses:
        entry["special_bonus_premium"] = {
            scheme: {"employee_rate": _rate(premium.employee_rate), "employer_rate": _rate(premium.employer_rate)}
            for scheme, premium in special_bonuses.items()
        }

    care = system_data.long_term_care.get(year)
    if care is not None:
        entry["long_term_care"] = {"total_rate": _rate(care.total_rate), "employee_share": _rate(care.employee_share)}
    support = system_data.child_care_support.get(year)
    if support is not None:
        entry["child_care_support"] = {
            "total_rate": _rate(support.total_rate),
            "employee_share": _rate(support.employee_share),
        }
    surtaxes = system_data.special_income_tax.get(year)
    if surtaxes:
        # 1 年に複数ありうる（2027 年〜は復興特別所得税と防衛特別所得税の 2 つ）。
        entry["special_income_tax"] = [
            {"name": surtax.name, "rate": _rate(surtax.rate)} for surtax in sorted(surtaxes, key=lambda s: s.name)
        ]
    for key, reduction in (
        ("income_tax_reduction", system_data.income_tax_reduction.get(year)),
        ("resident_tax_reduction", system_data.resident_tax_reduction.get(year)),
    ):
        if reduction is not None:
            entry[key] = {
                "name": reduction.name,
                "rate": _rate(reduction.rate),
                "cap": reduction.cap,
                "fixed": reduction.fixed,
            }
    return entry


def _by_upper_bound(bracket: Any) -> tuple[bool, int]:
    return (bracket.upper_bound is None, bracket.upper_bound or 0)


def all_records(system_data: SystemData) -> dict[str, Sequence[Record]]:
    """`data/raw` の CSV 名 → その全レコード。**全テーブルを漏れなく列挙する。**

    一部のテーブルだけを見ると、印を付けた値が申告から漏れても気づけない。
    実際の CSV と 1 対 1 であることは `test_export_json.py` が
    `data/raw/*.csv` を直接走査して検査する。
    """
    return {
        "health_insurance_rate": list(system_data.health_insurance.values()),
        "pension_rate": list(system_data.pension.values()),
        "employment_insurance_rate": list(system_data.employment_insurance.values()),
        "workers_accident_rate": list(system_data.workers_accident.values()),
        "child_care_contribution_rate": list(system_data.child_care_contribution.values()),
        "child_care_support_levy": list(system_data.child_care_support.values()),
        "long_term_care_rate": list(system_data.long_term_care.values()),
        "standard_bonus_limit": list(system_data.standard_bonus_limit.values()),
        "special_bonus_premium": list(system_data.special_bonus_premium.values()),
        "remuneration_grades": list(system_data.remuneration_boundaries),
        "remuneration_tables_health": list(system_data.remuneration_tables["health"]),
        "remuneration_tables_pension": list(system_data.remuneration_tables["pension"]),
        "salary_income_deduction": _flatten(system_data.salary_deduction),
        "basic_deduction": _flatten(system_data.basic_deduction),
        "income_tax_brackets": _flatten(system_data.income_tax_brackets),
        "resident_tax_brackets": _flatten(system_data.resident_tax_brackets),
        "resident_tax_per_capita": list(system_data.resident_tax_per_capita.values()),
        "resident_tax_exemption": list(system_data.resident_tax_exemption.values()),
        "resident_tax_adjustment": _flatten(system_data.resident_tax_adjustments),
        "special_income_tax": _flatten(system_data.special_income_tax),
        "income_tax_reduction": list(system_data.income_tax_reduction.values()),
        "resident_tax_reduction": list(system_data.resident_tax_reduction.values()),
    }


def _flatten(grouped: Mapping[int, Sequence[Record]]) -> list[Record]:
    """年でまとめてある表を 1 本のリストに崩す（`Mapping` / `Sequence` は共変なので型が通る）。"""
    return [record for records in grouped.values() for record in records]


def _unverified(system_data: SystemData) -> list[dict[str, Any]]:
    """一次資料に到達できていない値をテーブル名と年でまとめる。

    `source` の印を拾うので、`data/raw` 側で印を外せばここからも消える。
    年を持たないテーブル（等級表）は `years` が空配列になる。
    """
    found = []
    for name, records in sorted(all_records(system_data).items()):
        marked = [record for record in records if UNVERIFIED_MARKER in record.source]
        if marked:
            years = sorted({record.year for record in marked if isinstance(record, YearRecord)})
            found.append(
                {"table": name, "years": years, "note": "一次資料に到達できていない。data/raw の source を参照"}
            )
    return found


def _meta(system_data: SystemData, version: str) -> dict[str, Any]:
    years = system_data.available_years
    return {
        "version": version,
        "repository": "https://github.com/m-hiki/japan-takehome",
        "spec": "docs/reimplementation.md",
        "coverage": {
            "years": {"from": years[0], "to": years[-1]},
            "incomes_in_burden_table": list(TARGET_INCOMES),
        },
        # 固定条件は DEFAULT_CONDITIONS を唯一の正とする（ここに書き写すと二重管理になる）。
        "conditions": DEFAULT_CONDITIONS.model_dump(),
        "notes": {
            "reference_date": "各年の 4 月 1 日時点で適用される制度",
            "resident_tax_year": (
                "年 N の値は「年 N の所得に課される住民税」で、制度としては年度 N+1 のもの。"
                "実際に給与から引かれるのは前年の所得に対する額なので、UI で表示するときは注意"
            ),
            # `unverified` には載せない。印は行単位なので、出典のある `rate` まで未確定に見えてしまう。
            "resident_tax_breakdown": (
                "住民税所得割の内訳（prefectural_rate / municipal_rate）は税源移譲以後の年だけ。"
                "それ以前は一次資料に到達できておらず null（rate 自体には出典がある）。"
                "均等割の内訳は全年そろっている"
            ),
            "rates_are_strings": "率は文字列。十進として読むこと（double にすると 1 円ずれる年がある）",
            "absent_tables": "制度が存在しない年はキー自体が無い（null は置かない）",
            "grades_are_shared": (
                "等級表は valid_from をキーに 1 度だけ持つ。各年の health_grades / pension_grades が参照キー"
            ),
            "sources": "出典は data/raw の source 列と docs/data-sources.md にある（サイズのため JSON には含めない）",
        },
        "unverified": _unverified(system_data),
    }


def read_version(root: Path) -> str:
    """`pyproject.toml` のバージョン（CalVer）。`make version` と同じ値。"""
    with (root / "pyproject.toml").open("rb") as handle:
        version: str = tomllib.load(handle)["project"]["version"]
    return version


def build(system_data: SystemData, version: str) -> dict[str, Any]:
    """`system.json` の中身を組み立てる。"""
    return {
        "meta": _meta(system_data, version),
        "remuneration_grades": _grades(system_data),
        "years": {str(year): _year_entry(system_data, year) for year in system_data.available_years},
    }


def dump(system_data: SystemData, version: str) -> str:
    """JSON 文字列にする。差分を読めるように整形して書き出す。"""
    return json.dumps(build(system_data, version), ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def generate(raw_dir: Path, output_path: Path, root: Path) -> int:
    """制度データを JSON へ書き出す。収録年数を返す。

    `root` は `pyproject.toml` の場所（バージョンをメタ情報に入れるため）。
    """
    system_data = load_system_data(raw_dir)
    version = read_version(root)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dump(system_data, version), encoding="utf-8")
    years = len(system_data.available_years)
    logger.info("生成: %s（%d 年・v%s）", output_path, years, version)
    return years
