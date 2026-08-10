"""`data/generated` から `graphs/` の PNG を生成する。

配色は検証済みパレットに従う。年収帯は「順序のある量」なので推移グラフでは単一色相の
ordinal ランプ、内訳グラフの費目は「識別」なので categorical スロットを使う。
軸ラベルは環境に依存する日本語フォントを避けて英語で描画する（和名の対応は
`docs/dataset-columns.md` を参照）。
"""

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.axes import Axes  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from PIL import Image  # noqa: E402

from japan_takehome.configs.log import logger  # noqa: E402

SURFACE = "#fcfcfb"
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#898781"
GRIDLINE = "#e1e0d9"
BASELINE = "#c3c2b7"

ORDINAL_BLUE: tuple[str, ...] = ("#86b6ef", "#3987e5", "#256abf", "#184f95", "#0d366b")
"""年収帯（順序あり）用の単一色相ランプ。5 ステップで検証済み。"""

CATEGORICAL: tuple[str, ...] = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4")
"""負担の費目（識別）用の categorical スロット 1〜5。隣接ペアで検証済み。"""

TREND_INCOMES: tuple[int, ...] = (3_000_000, 5_000_000, 8_000_000, 12_000_000, 20_000_000)
"""推移グラフで描く年収帯。`TARGET_INCOMES` を全部描くと線が重なって読めないため代表 5 帯に絞る。

#75 で 1 億円まで広げた高額帯はここに入れていない。制度の分岐が 5,000 万円以降で変わらず、
線が重なるだけで読み取れるものが増えないため（内訳グラフには全帯が出る）。
"""

BREAKDOWN_COMPONENTS: tuple[tuple[str, str], ...] = (
    ("health_insurance", "Health insurance"),
    ("pension_insurance", "Employees' pension"),
    ("employment_insurance", "Employment insurance"),
    ("income_tax", "Income tax"),
    ("resident_tax", "Resident tax"),
)

_SAVE_METADATA = {"Software": "japan-takehome"}
"""matplotlib のバージョン文字列が PNG に混ざると差分が出るため固定する。"""

OUTPUT_NAMES: tuple[str, ...] = (
    "effective_burden_rate_trend.png",
    "take_home_rate_trend.png",
    "burden_breakdown_by_income.png",
    "labor_cost_breakdown.png",
)
"""`graphs/` に置くファイル。描く側と検証する側で同じ並びを使う。"""

SOURCE_DIGEST_KEY = "DatasetSHA256"
"""PNG に埋める「どの生成データセットから描いたか」の印（tEXt チャンクのキー）。

**PNG はバイト単位で再現しないため、`git diff` では古さを検出できない**（macOS と Linux で
アンチエイリアスが変わる）。そこで元データのハッシュだけを PNG に持たせ、
現在の `burden_table.csv` と一致するかを検証する（`verify_freshness`）。バイト一致は
要求せず由来だけを見るので、OS 差では落ちない。

`data/generated` が動いたのにグラフを描き直し忘れる事故が実際に起きたため入れた（Issue #77）。
"""

_DPI = 144


def expected_outputs(output_dir: Path) -> list[Path]:
    """このリポジトリが持つべきグラフのパス。"""
    return [output_dir / name for name in OUTPUT_NAMES]


def _apply_style() -> None:
    """フォントと配色を固定する（環境差が PNG の差分にならないようにする）。"""
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "figure.facecolor": SURFACE,
            "axes.facecolor": SURFACE,
            "savefig.facecolor": SURFACE,
            "svg.hashsalt": "japan-takehome",
        }
    )


def _style_axes(ax: Axes, *, grid_axis: Literal["both", "x", "y"] = "y") -> None:
    """罫線と軸を控えめにする（データより目立たせない）。"""
    ax.set_axisbelow(True)
    ax.grid(axis=grid_axis, color=GRIDLINE, linewidth=1)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(BASELINE)
    ax.tick_params(colors=INK_MUTED, length=0)
    for label in (*ax.get_xticklabels(), *ax.get_yticklabels()):
        label.set_color(INK_MUTED)


def _title(ax: Axes, title: str, subtitle: str) -> None:
    ax.set_title(title, color=INK_PRIMARY, fontsize=13, fontweight="bold", loc="left", pad=18)
    ax.annotate(
        subtitle,
        xy=(0, 1),
        xytext=(0, 6),
        xycoords="axes fraction",
        textcoords="offset points",
        color=INK_SECONDARY,
        fontsize=9,
    )


YEAR_TICK_STEP = 5
"""X 軸に年のラベルを打つ間隔。収録 31 年すべてに打つとラベルが重なって読めない。"""


def _year_ticks(years: Sequence[int]) -> list[int]:
    """ラベルを打つ年。先頭から `YEAR_TICK_STEP` 年刻みで、最終年は必ず含める。

    最終年が直前の刻みと近すぎるとラベルが重なるため、間隔が 2 年未満ならその刻みを落とす。
    ただし先頭年は落とさない（収録が 2 年しかない場合、軸が広いので重ならない）。
    """
    first, last = min(years), max(years)
    ticks = list(range(first, last + 1, YEAR_TICK_STEP))
    if ticks[-1] != last:
        if last - ticks[-1] < 2 and len(ticks) > 1:
            ticks.pop()
        ticks.append(last)
    return ticks


def _income_label(income: int) -> str:
    """年収を「¥3M」形式で表す。100 万円未満の端数がある帯は「¥1.2M」と小数第 1 位まで出す。

    整数除算だけだと 100 / 120 / 150 / 180 万円がすべて «¥1M» になってしまう。
    """
    millions = income / 1_000_000
    return f"¥{millions:.0f}M" if income % 1_000_000 == 0 else f"¥{millions:.1f}M"


def _save(fig: Figure, path: Path, source_digest: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=_DPI, bbox_inches="tight", metadata=_SAVE_METADATA | {SOURCE_DIGEST_KEY: source_digest})
    plt.close(fig)
    logger.info("生成: %s", path)


def dataset_digest(dataset_path: Path) -> str:
    """生成データセットの内容ハッシュ。グラフの由来を表す印になる。"""
    return hashlib.sha256(dataset_path.read_bytes()).hexdigest()


def read_source_digest(png_path: Path) -> str | None:
    """PNG に埋まっている元データのハッシュ。印が無ければ `None`。

    Issue #77 より前に描かれた PNG には印が無いため、`None` は「古い」として扱う。
    描画が中断して壊れたファイルが残っている場合も、読めない＝印が無いとみなす
    （`make plot` をやり直せば直る状態なので、検証の答えとしては「古い」で正しい）。
    壊れ方によって `UnidentifiedImageError` と素の `OSError` のどちらも飛ぶため
    `OSError` で受ける。

    ただし**ファイルに届かない類の失敗は「印が無い」ではない**ので素通しする。存在しないパス・
    ディレクトリ指定は呼び出し側のバグで、権限エラーは環境の問題。ここで握り潰すと
    「グラフが古い」と報告してしまい、`make plot` をやり直しても直らない原因を探すことになる。
    """
    try:
        with Image.open(png_path) as image:
            value = image.info.get(SOURCE_DIGEST_KEY)
            # 印は IDAT より前に入るので、`Image.open` は書きかけの PNG でも印だけ読めてしまう
            # （遅延読み込みのため）。それを「印がある＝最新」と答えると、壊れた画像が
            # README に貼られたまま CI を通る。チャンクの CRC まで見て弾く。
            # ピクセルのデコードはしないので、4 枚でも 1 ミリ秒に満たない。
            image.verify()
    except (FileNotFoundError, IsADirectoryError, PermissionError):
        raise
    except OSError:
        return None
    return value if isinstance(value, str) else None


def verify_freshness(dataset_path: Path, output_dir: Path) -> list[Path]:
    """現在の生成データセットから描かれていないグラフを返す（空なら最新）。

    ファイルが無い場合も「古い」として返す。`make plot` を実行せずに検証できるので、
    描き直しのコストなしに CI へ入れられる。
    """
    expected = dataset_digest(dataset_path)
    return [path for path in expected_outputs(output_dir) if not path.is_file() or read_source_digest(path) != expected]


def _plot_rate_trend(
    frame: pd.DataFrame, column: str, title: str, subtitle: str, path: Path, source_digest: str
) -> None:
    """年収帯別に率の推移を描く（線 2px・マーカー 8px・凡例あり）。"""
    fig, ax = plt.subplots(figsize=(9, 5))
    for color, income in zip(ORDINAL_BLUE, TREND_INCOMES, strict=True):
        series = frame[frame["annual_income"] == income].sort_values("year")
        ax.plot(
            series["year"],
            series[column] * 100,
            color=color,
            linewidth=2,
            marker="o",
            markersize=5,
            markeredgecolor=SURFACE,
            markeredgewidth=1.5,
            label=_income_label(income),
        )

    _title(ax, title, subtitle)
    # 収録年だけを目盛りにする（既定のままだと 2007.5 のような存在しない年が出る）。
    # ラベルは 5 年おきに打ち、年ごとの区切りは補助目盛りで示す。
    years = sorted(frame["year"].unique().tolist())
    ax.set_xticks(_year_ticks(years))
    ax.set_xticks(years, minor=True)
    ax.set_xlabel("Year", color=INK_MUTED, fontsize=9)
    ax.set_ylabel("%", color=INK_MUTED, fontsize=9)
    ax.yaxis.set_major_formatter(lambda value, _: f"{value:.0f}%")
    _style_axes(ax)
    ax.tick_params(axis="x", which="minor", length=3, color=BASELINE)

    legend = ax.legend(title="Annual income", frameon=False, loc="center left", bbox_to_anchor=(1.02, 0.5), fontsize=9)
    legend.get_title().set_color(INK_SECONDARY)
    legend.get_title().set_fontsize(9)
    for text in legend.get_texts():
        text.set_color(INK_SECONDARY)

    _save(fig, path, source_digest)


def plot_burden_breakdown(frame: pd.DataFrame, path: Path, source_digest: str) -> None:
    """最新年について、年収帯ごとの負担内訳（対年収比）を横積み棒で描く。"""
    year = int(frame["year"].max())
    target = frame[frame["year"] == year].sort_values("annual_income")
    labels = [_income_label(income) for income in target["annual_income"]]
    positions = range(len(target))

    fig, ax = plt.subplots(figsize=(9, 6))
    left = pd.Series(0.0, index=target.index)
    for color, (column, label) in zip(CATEGORICAL, BREAKDOWN_COMPONENTS, strict=True):
        width = target[column] / target["annual_income"] * 100
        ax.barh(
            list(positions),
            width,
            left=left,
            color=color,
            height=0.62,
            edgecolor=SURFACE,
            linewidth=2,
            label=label,
        )
        left = left + width

    # 合計負担率を棒の端に直接ラベルする（低コントラストな塗りに対する救済）。
    for position, total in zip(positions, left, strict=True):
        ax.annotate(
            f"{total:.1f}%",
            xy=(total, position),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            color=INK_PRIMARY,
            fontsize=9,
            fontweight="bold",
        )

    ax.set_yticks(list(positions), labels)
    ax.invert_yaxis()
    ax.set_xlim(0, float(left.max()) * 1.15)
    ax.xaxis.set_major_formatter(lambda value, _: f"{value:.0f}%")
    _title(
        ax,
        f"Burden breakdown by income band ({year})",
        "Share of annual income, Tokyo / under 40 / no dependents",
    )
    ax.set_xlabel("Share of annual income", color=INK_MUTED, fontsize=9)
    _style_axes(ax, grid_axis="x")

    legend = ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, -0.16), ncol=5, fontsize=9)
    for text in legend.get_texts():
        text.set_color(INK_SECONDARY)

    _save(fig, path, source_digest)


LABOR_COST_COMPONENTS: tuple[tuple[str, str], ...] = (
    ("take_home", "Take-home"),
    ("__employee_burden", "Employee burden"),
    ("employer_total", "Employer burden"),
)
"""総人件費の内訳。左から «手取り / 本人負担 / 事業主負担» の順に積む。"""


def plot_labor_cost_breakdown(frame: pd.DataFrame, path: Path, source_digest: str) -> None:
    """最新年について「会社が支払う総額」がどう分配されるかを横積み棒で描く。

    額面年収は総人件費の一部でしかない。手取りが総人件費に占める割合を直接ラベルする。
    """
    year = int(frame["year"].max())
    target = frame[frame["year"] == year].sort_values("annual_income").copy()
    target["__employee_burden"] = target["total_burden"]
    labels = [_income_label(income) for income in target["annual_income"]]
    positions = range(len(target))

    fig, ax = plt.subplots(figsize=(9, 6))
    left = pd.Series(0.0, index=target.index)
    for color, (column, label) in zip(CATEGORICAL[: len(LABOR_COST_COMPONENTS)], LABOR_COST_COMPONENTS, strict=True):
        width = target[column] / target["total_labor_cost"] * 100
        ax.barh(
            list(positions),
            width,
            left=left,
            color=color,
            height=0.62,
            edgecolor=SURFACE,
            linewidth=2,
            label=label,
        )
        left = left + width

    # 手取りが総人件費に占める割合を棒の左端に直接ラベルする。
    shares = target["take_home"] / target["total_labor_cost"] * 100
    for position, share in zip(positions, shares, strict=True):
        ax.annotate(
            f"{share:.1f}%",
            xy=(share, position),
            xytext=(-6, 0),
            textcoords="offset points",
            va="center",
            ha="right",
            color=SURFACE,
            fontsize=9,
            fontweight="bold",
        )

    ax.set_yticks(list(positions), labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.xaxis.set_major_formatter(lambda value, _: f"{value:.0f}%")
    _title(
        ax,
        f"Where total labor cost goes ({year})",
        "Share of total labor cost (gross pay + employer contributions) · Tokyo / under 40 / no dependents",
    )
    ax.set_xlabel("Share of total labor cost", color=INK_MUTED, fontsize=9)
    _style_axes(ax, grid_axis="x")

    legend = ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, -0.16), ncol=3, fontsize=9)
    for text in legend.get_texts():
        text.set_color(INK_SECONDARY)

    _save(fig, path, source_digest)


def plot(dataset_path: Path, output_dir: Path) -> list[Path]:
    """生成データセットからすべてのグラフを描き直す。"""
    if not dataset_path.is_file():
        raise FileNotFoundError(f"データセットが見つからない（先に generate を実行する）: {dataset_path}")
    frame = pd.read_csv(dataset_path)
    digest = dataset_digest(dataset_path)
    _apply_style()

    outputs = expected_outputs(output_dir)
    burden_path, take_home_path, breakdown_path, labor_cost_path = outputs

    _plot_rate_trend(
        frame,
        "effective_burden_rate",
        "Effective burden rate by income band",
        "Taxes and social insurance as a share of annual income · Tokyo / under 40 / no dependents",
        burden_path,
        digest,
    )
    _plot_rate_trend(
        frame,
        "take_home_rate",
        "Take-home rate by income band",
        "Take-home pay as a share of annual income · Tokyo / under 40 / no dependents",
        take_home_path,
        digest,
    )
    plot_burden_breakdown(frame, breakdown_path, digest)
    plot_labor_cost_breakdown(frame, labor_cost_path, digest)

    return outputs
