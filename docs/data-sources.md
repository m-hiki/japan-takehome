# データ出典

`data/raw` の各 CSV は行ごとに `source` 列を持ち、その値の根拠を記録している。
ここでは出典元の一覧・取得日・利用条件をまとめる。

取得日は資料ごとに異なる（下表の «取得日» 列）。`data/raw` の `source` 列にも
同じ日付が入っているので、CSV の行だけを見ても「いつ時点の資料に基づく値か」が分かる。

## 出典元

| 機関 | 資料 | URL | 使っている項目 | 取得日 |
|---|---|---|---|---|
| 全国健康保険協会（協会けんぽ） | 都道府県毎の保険料額表 | <https://www.kyoukaikenpo.or.jp/g7/cat330/sb3150/> | 健康保険料率（東京都）、健康保険の標準報酬月額等級表 | 2026-07-27 |
| 全国健康保険協会 | 協会けんぽ東京支部 | <https://www.kyoukaikenpo.or.jp/shibu/tokyo/> | 健康保険料率（東京都） | 2026-07-28 |
| 全国健康保険協会 | 平成 22 年度保険料額表（平成 22 年 3 月分から）東京 | <https://www.kyoukaikenpo.or.jp/assets/20100209-182814.pdf> | 2010 年の健康保険料率（全等級から逆算） | 2026-07-28 |
| 厚生労働省 | 健康保険法等の一部を改正する法律の施行について（平成 18 年 6 月 21 日庁保発第 621001 号） | <https://www.mhlw.go.jp/web/t_doc?dataId=00tb4331&dataType=1&pageNo=1> | 2007 年 3 月以前の健康保険の標準報酬月額等級表（39 等級） | 2026-07-28 |
| 全国健康保険協会大阪支部 | 協会けんぽ（旧政府管掌健康保険）財政の推移（令和 7 年 10 月 14 日 評議会資料 1-2 別紙 1） | <https://www.kyoukaikenpo.or.jp/shibu/osaka/assets/1014-04.pdf> | 政管健保時代の保険料率の改定月、健康保険の標準報酬の下限引上げ時期 | 2026-07-28 |
| 日本年金機構 | 厚生年金保険料率と標準報酬月額等級の変遷表（案内ページ） | <https://www.nenkin.go.jp/service/kounen/hokenryo/ryogaku/20140710.html> | 下記 2 つの PDF の入口 | 2026-07-28 |
| 日本年金機構 | 厚生年金保険 標準報酬月額等級の変遷（PDF・実データ） | <https://www.nenkin.go.jp/service/kounen/hokenryo/ryogaku/20140710.files/standard_insurance_2.pdf> | 厚生年金の標準報酬月額等級表、報酬月額の区切り（両制度・全期間で共通） | 2026-07-28 |
| 厚生労働省 | 厚生年金等の標準報酬月額の上限の段階的引上げについて | <https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/0000147284_00024.html> | 2027〜2029 年の厚生年金の標準報酬月額上限（施行前） | 2026-07-28 |
| 日本年金機構 | 厚生年金保険料率表（PDF・第 1 種〜第 7 種の料率沿革） | <https://www.nenkin.go.jp/service/nenkinkiroku/torikumi/sonota/sonota/20120803.files/standard_insurance.pdf> | 1995〜2013 年の厚生年金保険料率 | 2026-07-28 |
| 日本年金機構 | 厚生年金保険料額表 | <https://www.nenkin.go.jp/service/kounen/hokenryo/ryogaku/ryogakuhyo/index.html> | 2014 年以降の厚生年金保険料率 | 2026-07-28 |
| 厚生労働省 | 雇用保険料率について | <https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/0000108634.html> | 雇用保険料率（一般の事業・労働者負担／事業主負担） | 2026-07-28 |
| 厚生労働省 | 令和 4 年度雇用保険料率のご案内（LL040330保01） | <https://www.mhlw.go.jp/content/000921550.pdf> | 2021・2022 年度の雇用保険料率 | 2026-07-28 |
| 厚生労働省 | 令和 7 年度 雇用保険料率のご案内（LL070207保01） | <https://www.mhlw.go.jp/content/001401966.pdf> | 2025 年度の雇用保険料率 | 2026-07-28 |
| 厚生労働省 労働政策審議会職業安定分科会雇用保険部会 | 雇用保険料率関係資料（資料 No.2-2）「雇用保険料及び国庫負担の推移」 | <https://www.mhlw.go.jp/stf/shingi/2r9852000000zoo5-att/2r9852000000zoqv.pdf> | 1995〜2003 年度の雇用保険料率（失業等給付分・二事業分の内訳） | 2026-07-28 |
| 厚生労働省 | 雇用保険率を変更する告示案要綱についての諮問及び答申（平成 14 年 8 月 23 日報道発表） | <https://www.mhlw.go.jp/houdou/2002/08/h0823-2.html> | 2002 年度の雇用保険料率（改定日が年度途中であることの確認） | 2026-07-28 |
| 茨城労働局職業安定課 | 雇用ニュース 第 226 号（2001 年 2 月）「雇用保険法改正のお知らせ」 | <https://jsite.mhlw.go.jp/ibaraki-roudoukyoku/content/contents/koyou_news_200102.pdf> | 2001 年度の雇用保険料率（労使別の内訳） | 2026-07-28 |
| 厚生労働省 | 政府管掌健康保険関係資料 | <https://www.mhlw.go.jp/bunya/iryouhoken/database/seido/dl/gaiyou.pdf> | 政府管掌健康保険の保険料率（2009 年 8 月以前） | 2026-07-27 |
| 国税庁 | No.2260 所得税の税率 | <https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/2260.htm> | 所得税の速算表 | 2026-07-27 |
| 国税庁 | 令和 7 年度税制改正による所得税の基礎控除の見直し等について | <https://www.nta.go.jp/users/gensen/2025kiso/index.htm> | 2025 年分の基礎控除・給与所得控除 | 2026-07-27 |
| 国税庁 | 給与所得控除・基礎控除・復興特別所得税に関する各タックスアンサー | <https://www.nta.go.jp/taxes/shiraberu/taxanswer/> | 給与所得控除、基礎控除、復興特別所得税 | 2026-07-27 |
| 総務省 | これまでの個人住民税の主な改正について（令和 3 年度第 1 回 資料 3） | <https://www.soumu.go.jp/main_content/000767350.pdf> | 均等割の税率改正の推移、所得割の税率の推移、税源移譲 | 2026-07-28 |
| 総務省 | 地方税制度｜個人住民税 | <https://www.soumu.go.jp/main_sosiki/jichi_zeisei/czaisei/czaisei_seido/150790_06.html> | 住民税の所得割・均等割・調整控除 | 2026-07-27 |
| 横浜市 | 令和 7 年度税制改正（いわゆる年収の壁への対応）のよくある質問 | <https://www.city.yokohama.lg.jp/kurashi/koseki-zei-hoken/zeikin/y-shizei/kojin-shiminzei-kenminzei/r7kaiseisitumon.html> | 令和 7 年度改正後も住民税の基礎控除が 43 万円で据え置きであること（調整控除の人的控除差 5 万円が不変） | 2026-07-28 |
| 東京都主税局 | 個人住民税 | <https://www.tax.metro.tokyo.lg.jp/kazei/life/kojin_ju> | 東京都特別区の均等割・所得割 | 2026-07-27 |
| 財務省 | 個人所得課税の税率等の推移 | <https://www.mof.go.jp/tax_policy/summary/income/033.pdf> | 税率構造の変遷の確認 | 2026-07-27 |

資料の読み方（マトリクス形式の変遷表、審議会資料の扱いなど）で注意すべき点は
[`docs/adding-a-year.md`](./adding-a-year.md) の «一次資料を読むときの注意» にまとめてある。

## ファイルと出典の対応

| ファイル | 主な出典 |
|---|---|
| `health_insurance_rate.csv` | 全国健康保険協会（2010 年以降）／厚生労働省・社会保険庁（政管健保時代） |
| `pension_rate.csv` | 日本年金機構、厚生労働省 |
| `employment_insurance_rate.csv` | 厚生労働省 |
| `remuneration_grades.csv` | 日本年金機構・全国健康保険協会（報酬月額の区切りは両制度で共通） |
| `remuneration_tables_health.csv` | 全国健康保険協会 |
| `remuneration_tables_pension.csv` | 日本年金機構、厚生労働省（2027 年以降の上限引上げ） |
| `salary_income_deduction.csv` | 国税庁 |
| `basic_deduction.csv` | 国税庁（所得税）／総務省・東京都主税局（住民税） |
| `income_tax_brackets.csv` | 国税庁 |
| `resident_tax_brackets.csv` | 総務省 |
| `resident_tax_per_capita.csv` | 東京都主税局、総務省 |
| `resident_tax_adjustment.csv` | 総務省、横浜市（令和 7 年度改正後も差が不変であること） |
| `special_income_tax.csv` | 国税庁 |
| `tax_reduction.csv` | 国税庁、総務省（現時点で該当年なし・空ファイル） |

## 未収録年と必要な出典

Issue #1 の対象期間は 1995〜2025 年だが、現在収録済みの年は **2007・2013・2020・2025** である。
未収録年を追加するには、その年について以下を一次資料で確定する必要がある。

| 期間 | 追加時に確定が必要な項目 |
|---|---|
| 1995〜2006 年 | 住民税の累進税率・均等割額（東京都特別区）、定率減税（1999〜2006 年）・特別減税（1995 年）の率と上限、所得税速算表（1995〜1998 年の 5 段階／1999〜2006 年の 4 段階） |
| 2008〜2012 年 | （社会保険はすべて収録済み。所得税・住民税のみ） |
| 2014〜2019 年 | （同上） |
| 2021〜2024 年 | 2024 年の定額減税、所得税・住民税 |

**社会保険は 3 制度すべて収録済み**で上表から外れている。雇用保険料率（#4）、
厚生年金の保険料率・標準報酬月額等級表（#5）、健康保険の保険料率・標準報酬月額等級表（#6）。

残っているのは**所得税（#8）と減税措置（#9）**だけ。社会保険（#4 #5 #6）と住民税（#7）は
1995〜2025 年が完成している。

住民税のうち `basic_deduction.csv` の住民税列は所得税列と同じファイルにあるため #8 で扱う
（住民税側の値は 1995〜2019 年が 33 万円、2020 年以降が 43 万円）。

計算ロジックは年による分岐を持たないため、追加作業は `data/raw` への行追加と
`test/unit/test_loaders.py` の `EXPECTED_YEARS` 更新だけで完結する。

## 利用条件

### 元データ（公的機関の公表資料）

本プロジェクトが参照した制度データは、いずれも日本の公的機関が公表している情報である。
多くは[政府標準利用規約（第 2.0 版）](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0)
または各機関のサイト利用規約に基づき、**出典を明示すれば複製・改変・再配布が可能**とされている。

- 二次利用の可否と条件は機関ごとに異なるため、再配布する場合は上表の各 URL の利用規約を必ず確認する。
- 本リポジトリは制度データを**そのまま転載するのではなく、計算に必要な数値を抽出して構造化**している。

### 本リポジトリの成果物

- **コード**（`src/`・`test/`）: MIT License（[`LICENSE`](../LICENSE)）
- **生成データセット**（`data/generated/`）・**グラフ**（`graphs/`）: MIT License の下で提供するが、
  利用の際は本リポジトリと、上表の元データの出典を併記することを推奨する。

制度データの解釈・端数処理には [`docs/assumptions.md`](./assumptions.md) の前提が含まれる。
生成値は**公的機関が算出した公式値ではない**。実際の税額・保険料額の確認には
所轄の税務署・年金事務所・自治体の情報を参照すること。
