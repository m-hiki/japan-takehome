"""検算ベクトルの生成（`verification.py`）の検査。

表そのものの中身は `make verify-generated` が `docs/verification.md` との差分で見ている。
ここで確かめるのは **`_check` がガードとして実際に働くこと**。`_check` は「表に書いた値」と
「`BurdenRow` の列」が一致することを確かめるためにあるが、通る経路しか実行しないと、
同じ値どうしを比べる恒等式に書き換わっても気づけない。ずらした行を食わせて例外になることを
直接押さえる。
"""

import re

import pytest
from pytest_mock import MockerFixture

from japan_takehome import pipeline, verification
from japan_takehome.calculators.takehome import calculate_burden
from japan_takehome.loaders.raw import SystemData
from japan_takehome.models.conditions import TARGET_INCOMES, TARGET_YEARS
from japan_takehome.models.result import BurdenRow
from japan_takehome.models.system import YearSystem


class TestCheckGuardsColumns:
    """`BurdenRow` の列を 1 円ずらすと検算表の生成が失敗する。"""

    @staticmethod
    def _tamper(monkeypatch: pytest.MonkeyPatch, field: str) -> None:
        """`build_markdown` が使う `calculate_burden` を、指定の列だけ 1 円ずらして返すものに差し替える。"""

        def tampered(system: YearSystem, income: int, *args: object, **kwargs: object) -> BurdenRow:
            row = calculate_burden(system, income, *args, **kwargs)  # type: ignore[arg-type]
            return row.model_copy(update={field: getattr(row, field) + 1})

        monkeypatch.setattr(verification, "calculate_burden", tampered)

    @pytest.mark.parametrize(
        ("field", "label"),
        [
            ("basic_deduction_income_tax", "基礎控除（所得税）"),
            ("basic_deduction_resident_tax", "基礎控除（住民税）"),
            ("income_tax", "所得税"),
            ("social_insurance_total", "社会保険合計"),
        ],
    )
    def test_列がずれていれば生成が失敗する(
        self, system_data: SystemData, monkeypatch: pytest.MonkeyPatch, field: str, label: str
    ) -> None:
        self._tamper(monkeypatch, field)

        with pytest.raises(ValueError, match=re.escape(f"{label}の検算表が実装と一致しない")):
            verification.build_markdown(system_data)

    def test_ずらさなければ全ケースを生成できる(self, system_data: SystemData) -> None:
        # 上のテストが「常に失敗する」ことで通ってしまわないよう、素通りする側も押さえる。
        markdown = verification.build_markdown(system_data)

        assert markdown.count("\n## ") == len(verification.CASES)
        assert "基礎控除（所得税）" in markdown
        assert "基礎控除（住民税）" in markdown


class TestPreambleRowCount:
    """前文の «全 N 行» が `burden_table.csv` の実際の行数と一致する。

    前文は「ここに載っているのは一部で、網羅は CSV を見ろ」と読者を誘導する。N がずれると
    別実装者が突き合わせるべき行数を取り違える。`verification.py` は生成側と同じ
    `resolve_target_years` を経由してこの数を出すが、経由していること自体は型に現れないため
    （`available_years` を直接掛けても通ってしまう）、両者を突き合わせて押さえる。
    """

    @staticmethod
    def _stated_rows(markdown: str) -> int:
        match = re.search(r"全 ([\d,]+) 行の突き合わせには", markdown)
        assert match, "前文に «全 N 行の突き合わせには» が見当たらない"
        return int(match.group(1).replace(",", ""))

    def test_生成される行数と一致する(self, system_data: SystemData) -> None:
        markdown = verification.build_markdown(system_data)

        assert self._stated_rows(markdown) == len(pipeline.build_rows(system_data))

    def test_TARGET_YEARSの外の年を数えない(self, system_data: SystemData, mocker: MockerFixture) -> None:
        # 翌年度の制度データを先に入れると `available_years` だけが伸びる。前文が
        # `available_years` を直接掛けていれば、生成されない年のぶんまで数えて水増しされる。
        mocker.patch.object(
            SystemData,
            "available_years",
            new_callable=mocker.PropertyMock,
            return_value=[*TARGET_YEARS, max(TARGET_YEARS) + 1],
        )
        markdown = verification.build_markdown(system_data)

        assert self._stated_rows(markdown) == len(TARGET_YEARS) * len(TARGET_INCOMES)
