# 開発ガイド

収集スクリプトの実行方法、データファイルの形式、環境変数をまとめる。
Web アプリの設計と移行の経緯は [`webapp-design.md`](./webapp-design.md) を参照。

## セットアップ

```bash
uv venv && uv pip install -r requirements.txt   # Python 側の依存
gcloud auth application-default login           # ローカル実行時の認証
cp .env.example .env                            # 環境変数を埋める
go test ./... && go run ./cmd/server            # サーバ (http://localhost:8080)
```

すべてのスクリプトはリポジトリのルートから実行する想定 (例: `python3 scripts/collect/fetch_missing_lists.py`)。

## 環境変数

`.env` に書く。雛形は [`../.env.example`](../.env.example)。`.env` はコミットしない (API キーが入るため)。

| 変数 | 用途 |
| --- | --- |
| `GOOGLE_CLOUD_PROJECT` | **必須。** Firestore を置いている GCP プロジェクト |
| `GOOGLE_CLOUD_QUOTA_PROJECT` | API 呼び出しのクォータの付け先。ADC が別プロジェクトを向いているとき用 |
| `FIRESTORE_DATABASE` | **必須。** 使う Firestore データベース |
| `MAPS_API_KEY` | Maps JavaScript API のキー。空にすると地図が出ない (ツリーと検索は動く) |
| `MAPS_MAP_ID` | 省くと開発用の `DEMO_MAP_ID` にフォールバックする |
| `RECAPTCHA_SITE_KEY` | 空にすると bot 検証を飛ばす。ローカル開発時のみ空にする |
| `SLACK_WEBHOOK_URL` | 報告の通知先。空にすると通知を送らない。ローカル開発では空のままにする |
| `PORT` | サーバの待ち受けポート。省略時 8080 |
| `DEV` | 収集スクリプト用の端末シリアル。`adb devices` で確認する |

読み込みは Go が [godotenv](https://github.com/joho/godotenv)、Python が [python-dotenv](https://github.com/theskumar/python-dotenv)。
どちらも**既存の環境変数を上書きしない**ので、`MAPS_MAP_ID=xxx go run ./cmd/server` のように前置きすれば一時的に差し替えられる。
本番 (Cloud Run) は `.env` を持たず、`--set-env-vars` で渡した値で動く。

Python 側は `scripts/store.py` の位置から親を辿るためカレントディレクトリに依存しないが、
**Go 側はカレントディレクトリの `.env` しか見ない**のでリポジトリのルートから起動すること。

`MAPS_API_KEY` はクライアントに露出するので、GCP コンソール側で HTTP リファラ制限をかけること。
ローカルで地図を表示するには `http://localhost:8080/*` を、
報告フォームを試すには reCAPTCHA のサイトキーに `localhost` を許可しておく必要がある。

Firestore は `(default)` ではなく名前付きデータベースに置いている。
同じプロジェクトに別用途のデータベースを足せるようにするため。
`(default)` はリネームできないので、名前付きにするなら作り直すしかない (詳細は [`webapp-design.md`](./webapp-design.md))。

## Web アプリ

- [`cmd/server/main.go`](../cmd/server/main.go) — Cloud Run で動かす静的配信 + API サーバ。
  `GET /api/lists` / `POST /api/reports` / `GET /api/config`。
- [`cmd/server/web/index.html`](../cmd/server/web/index.html) — 単一 HTML のフロント。
  Maps JavaScript API + 都道府県 ▶ 市区 ▶ エリア ▶ リストの入れ子ツリー + 報告フォーム。ビルド不要。
  階層は所在地 (`loc`) が親のフルパスになっていることを利用して組み立てる。
- [`cmd/server/tree_check.js`](../cmd/server/tree_check.js) — 上記の階層の組み立てを実データで検証する。
  `node cmd/server/tree_check.js` で実行。`index.html` の `<script>` をそのまま読み込んで動かす。
- [`scripts/store.py`](../scripts/store.py) — Firestore アクセスの集約先。
  ドキュメント ID の組み立て、所在地からの都道府県導出、upsert。
  `python3 scripts/store.py` で自己チェックが走る。

### 報告の通知 (Slack)

報告が `reports` に入るたびに Slack へ 1 通投げる。
仕組みと選定の理由は [`webapp-design.md`](./webapp-design.md) にある。

**Webhook URL の発行。**

1. https://api.slack.com/apps?new_app=1 を開く。
   雛形を選ばされたら、何も入っていないもの (**Blank app**) を選ぶ。
2. アプリ名 (例: `漏れ報告通知`) と投稿先のワークスペースを選んで **Create**。
3. 左メニューの **Incoming Webhooks** を開き、**Activate Incoming Webhooks** を On にする。
4. 画面が更新されて現れる **Add New Webhook to Workspace** を押し、投稿先のチャンネルを選んで **Authorize**。
5. **Webhook URLs for Your Workspace** に出た `https://hooks.slack.com/services/T.../B.../...` をコピーする。

チャンネルは Webhook ごとに固定される。
投稿先を変えるには Webhook を作り直すこと。
プライベートチャンネルに投げたい場合は、先にアプリをそのチャンネルに招待しておく。

**Secret Manager に置いて Cloud Run から参照する。**
URL を知っていれば誰でもチャンネルに投稿できるので、他のキーと違い環境変数に直書きしない。

```bash
# 末尾に改行を入れないため echo ではなく printf を使う。
printf %s 'https://hooks.slack.com/services/...' \
  | gcloud secrets create slack-webhook-url \
      --project sandbox-morita-1-441408 --data-file=-

gcloud secrets add-iam-policy-binding slack-webhook-url \
  --project sandbox-morita-1-441408 \
  --member serviceAccount:gmaps-list-finder@sandbox-morita-1-441408.iam.gserviceaccount.com \
  --role roles/secretmanager.secretAccessor

gcloud run services update google-maps-restaurant-list-finder \
  --project sandbox-morita-1-441408 --region asia-northeast1 \
  --set-secrets SLACK_WEBHOOK_URL=slack-webhook-url:latest
```

URL を差し替えるときは `gcloud secrets versions add slack-webhook-url --data-file=-` で新しいバージョンを足す。
参照は `:latest` なので、Cloud Run 側は次のデプロイで新しい値を拾う。

通知が来ないときは Cloud Logging で `Slack への通知に失敗` を探す。
報告そのものは通知の成否と無関係に Firestore に入っているので、取りこぼしは無い。

## CI/CD

Cloud Build で回す。設定は [`../cloudbuild.yaml`](../cloudbuild.yaml)。

| トリガ | 発火条件 | 動作 |
| --- | --- | --- |
| `google-maps-restaurant-list-finder-test-pr` | `master` への PR | 検査のみ |
| `google-maps-restaurant-list-finder-deploy-master` | `master` への push | 検査 + Cloud Run へデプロイ |

トリガ名はプロジェクト内で一意なので、リポジトリ名を頭に付けて他のリポジトリのものと並んでも区別できるようにしている。

検査は Go (`go vet` / `go test`)、Python (`locations.py` / `store.py` の自己チェック、`import_tsv.py --dry-run`)、
Node (`tree_check.js`) の 3 ステップ。
いずれも Firestore に接続しないので、CI 用のサービスアカウントにデータへの権限は要らない。

設定ファイルは 1 つにして、デプロイするかどうかだけを `_DEPLOY` 置換変数で切り替える。
2 つに分けると検査のステップが二重管理になるため。
`deploy-master` だけが `_DEPLOY=true` を渡し、PR 側は既定の `false` のままデプロイのステップを素通りする。

**ドキュメント・スライド・トリガ定義だけの変更ではビルドを起こさない。**
これはトリガ側の `ignoredFiles` で行う (`cloudbuild.yaml` には書けない)。
変更されたファイルが全部このパターンに一致するとビルドがスキップされる。
一致しないファイルが 1 つでもあれば通常どおり走る。
PR トリガが見るのは PR 全体の差分なので、コードを含む PR にドキュメントだけの commit を足しても走る。

### トリガの定義

トリガの定義は [`../triggers/`](../triggers) の YAML が正典。
設定を変えるときは YAML を直し、`import` で反映する。

```bash
P=sandbox-morita-1-441408
R=asia-northeast1

gcloud builds triggers import --source=triggers/deploy-master.yaml --project=$P --region=$R
gcloud builds triggers import --source=triggers/test-pr.yaml --project=$P --region=$R
```

`gcloud builds triggers update github` は使わない。
1 世代目の GitHub トリガ用のコマンドなので、このリポジトリのように Cloud Build のリポジトリ接続 (2 世代目) を使うトリガに投げると `INVALID_ARGUMENT` になる。

YAML の `id` と `resourceName` は既存のトリガを指す宛先。
GitHub 接続 (`gh`) ごと作り直すときは、この 2 行を消してから `import` すると新しく作られる。
トリガ名は後から変更できないので、名前を変えたいときも削除して作り直す。
トリガは状態を持たないので消して困るものはない。

`commentControl` は既定値の `COMMENTS_DISABLED` なので YAML には現れない。
PR を開いた時点で自動で走らせるための設定で、`COMMENTS_ENABLED` だとリポジトリのオーナーが `/gcbrun` とコメントするまで待たされる。
外部から PR が飛んでくるリポジトリではないので無効にしてよい。

ビルドは `cloud-build@` サービスアカウントで動く。
Cloud Run へのデプロイに要る `run.developer` / `iam.serviceAccountUser` / `artifactregistry.writer` を持たせてある。
`cloudbuild.yaml` の `options.logging: CLOUD_LOGGING_ONLY` は、
ユーザー指定のサービスアカウントを使う場合にログの出力先を明示しないとビルドが起動しないため。

GitHub 接続の作成には Cloud Build の P4SA (`service-*@gcp-sa-cloudbuild.iam.gserviceaccount.com`) に
`roles/secretmanager.admin` が要る (認可トークンを Secret Manager に置くため)。付与済み。

### 手動デプロイ

CI を通さずに出したいときはローカルから直接叩く。

```bash
gcloud run deploy google-maps-restaurant-list-finder \
  --project sandbox-morita-1-441408 \
  --source . \
  --region asia-northeast1 \
  --set-build-env-vars GOOGLE_BUILDABLE=./cmd/server
```

サービスアカウント・環境変数・`--allow-unauthenticated` は既存のサービスの設定を引き継ぐので、
変えたいときだけ `--service-account` や `--set-env-vars` を足す。
初回作成時のフルのコマンドは [`webapp-design.md`](./webapp-design.md) にある。

`--project` を明示しているのは、`gcloud config` の既定プロジェクトが別を向いているため。
グローバル設定は変えずにコマンド側で指定する。

`GOOGLE_BUILDABLE` は必須。
Go の buildpack はリポジトリ直下の main パッケージを探すが、ここでは `cmd/server` にしかないため、
指定しないとビルドが失敗する。

## 収集スクリプト

収集系は [`scripts/collect/`](../scripts/collect/) にまとめてある。
新しいエリアを足すときにしか動かさず、日常的に触るのは Web アプリの方だから。
`scripts/` 直下に残しているのは、どこからでも import される共通モジュール (`store.py` / `locations.py`) だけ。

5 本のうち 4 本は実機の Google マップアプリを adb + uiautomator で自動操作する。
Web 版の DevTools コンソールで抽出する方式も試したが、一度に数十件しか描画されず全件取得できないため廃止した。
残る `fetch_coords.py` は端末ではなく PC のブラウザを使う。

読み書きはすべて Firestore に対して行う。実行前に `.env` を用意すること。

- [`scripts/collect/fetch_share_urls.py`](../scripts/collect/fetch_share_urls.py) — フォロー中リストを一巡し、各リストの共有 URL を記録する。
  既知の名前はスキップするため resume-safe。
- [`scripts/collect/fetch_missing_lists.py`](../scripts/collect/fetch_missing_lists.py) — 3 種類 (トップリスト / トレンド / 地元で人気) が揃っていないエリアを算出し、
  エリア検索から未フォローのリストを開いて共有 URL を取得する。
  フォロー (保存) するのはトップリストのみ。
  `SEED=data/seed.tsv` を渡すと、まだ 1 件も無い新規エリアも対象にできる。
- [`scripts/collect/delete_lists.py`](../scripts/collect/delete_lists.py) — 親エリアのリストを保存済みの子エリアから保存を外す (トレンド / 地元で人気 を保存済みのエリアは除く)。
  **端末側の削除は不可逆。**
  Firestore には触らないので、共有 URL からの再フォローで復元できる。
- [`scripts/collect/fetch_coords.py`](../scripts/collect/fetch_coords.py) — **adb 不要。**
  エリアごとの代表 URL (トップリスト優先) を PC のブラウザで開き、リダイレクト後の URL から地図の中心座標を読んで、
  同一エリアの全リストの `lat` / `lng` を更新する。
  座標が入っているエリアはスキップするため resume-safe。
  [agent-browser](https://www.npmjs.com/package/agent-browser) が必要。
- [`scripts/collect/screen.py`](../scripts/collect/screen.py) — 端末を 1 手ずつ動かして画面をダンプし、開いているリストを記録する。
  `fetch_missing_lists.py` で開けないエリア (台湾など) を手で辿るときに使う。
  カードが出る場所ページの共有 URL を `open` で開き、下に送ってカードを探し、開いたリストを `record` で記録する。
  リスト自体の URL を渡されたときは `add <URL>` を使う。
  そのリストを記録し、同じエリアの残りの種類もエリアのページから探して記録する。
  所在地が決まらないエリアは記録せずに止まるので、`locations.py` に足してから流し直す。
- [`scripts/locations.py`](../scripts/locations.py) — エリア名から所在地を決める対応表。
  **新しいエリアを収集する前にここを更新する。**
  更新しないと収集スクリプトがそのリストを記録できない。
  同名の区 (中央区・北区) は端末から区別できないため所在地を手で与える必要がある。
  `python3 scripts/locations.py` で自己チェック。
- [`tools/adb-clip/`](../tools/adb-clip/) — クリップボード読み書き用に vendor した [polygraphene/adb-clip](https://github.com/polygraphene/adb-clip)。

クリップボードは Android 10 以降フォアグラウンド以外から読めないため、adb-clip を `app_process` 経由で使って回避している。
手順の詳細とハマりどころは [`adb-workflow.md`](./adb-workflow.md) を参照。

### 新しいエリアを追加する

1 エリアあたり 3 リスト (トップリスト / トレンド / 地元で人気) を取るのに 3〜4 分かかる。

**1. 所在地を決める。**
所在地が決まらないエリアは端末を触る前に対象から外れるので、ここが先。
[`data/seed.tsv`](../data/seed.tsv) の 2 列目に直接書く。
今後も同じ規則で増えるエリア種別なら、あわせて
[`scripts/locations.py`](../scripts/locations.py) の対応表
(`CITIES` / `WARDS` / `DISTRICTS` / `METRO`) にも足しておく
(`python3 scripts/locations.py` で自己チェックが走る)。
**シードの 2 列目は省略しないこと。**
省略すると `locations.py` の対応表からしか引けず、表に無いエリアは
「所在地未定義」で除外されて端末を触る前に落ちる。

所在地は必ず都道府県から始まる住所表記にする (`東京都豊島区` など)。
**この値がそのままツリーの親になる**ので、`池袋` の所在地を `東京都豊島区` にすれば豊島区の下にぶら下がる。
親にあたるエリア (この例なら豊島区) を収集していなくても、中間ノードは自動で補われる。

**2. シードに追記する。**

```
エリア名<TAB>所在地<TAB>検索語
```

検索語 (3 列目) は省略すると「所在地 + エリア名」で検索する。
**素の地名より、都道府県から始まる完全な住所の方が当たりやすい。**
素の地名は geo: がエリアページではなく駅・ランドマークのスポットページを開いてしまい、
カルーセルが無い = リスト無しと誤判定する原因になる
(「青山 東京」は空振りしたが、町名で引いた「東京都港区南青山」は 3 種類とも当たった)。
2 列目を住所表記で埋めておけば自動連結がそのまま住所になるので、
3 列目はランドマーク名・通称など自動連結が実在の住所にならないときだけ書く。

エリア名 (1 列目) は Google のリスト名と完全に一致させること。
カードの `content-desc` が `<エリア名>: トップリスト...` の形なので、
ここがずれると `カードが見つからない` で失敗する。
住所で検索したいだけなら 1 列目ではなく 3 列目を住所にする
(エリア名を `渋谷区渋谷` にするとカード名と合わず失敗する。
エリア名は `渋谷` のままで検索語を `東京都渋谷区渋谷` にする)。

**3. 端末を繋いで共有 URL を取る。**

```bash
DEV=192.0.2.1:37011 SEED=data/seed.tsv python3 scripts/collect/fetch_missing_lists.py
DEV=... SEED=data/seed.tsv MAX=2 python3 scripts/collect/fetch_missing_lists.py   # 動作確認
```

`SEED` を渡さないと、既に 1 件以上ある エリアの欠けている種別しか対象にならない。
新規エリアには必ず渡すこと。
`SEED` を渡したときは、シードに書いたエリアだけが対象になる。
Firestore へ 1 件ずつ書くので中断しても再開できる。

**1〜2 エリアだけ足すときは `seed.tsv` を丸ごと渡さないこと。**
シードにはリスト無しと確認済みの候補が数百エリア残してあり、全部渡すと走査し直して何時間もかかる。
実行には対象の行だけを書いた一時ファイルを渡す。
走査したエリアは `seed.tsv` に足しておき、3 種類とも揃ったエリアだけを外す。
1 種類でも欠けているエリアは、後から Google 側に足されることがあるので残す。

```bash
printf '宇治市\n' > /tmp/seed-one.tsv
DEV=... SEED=/tmp/seed-one.tsv python3 scripts/collect/fetch_missing_lists.py
```

所在地付きの検索語でカルーセルの無いページが開いたときは、エリア名だけで検索し直す
(`Osaka Metropolitan Area` は `大阪府Osaka Metropolitan Area` では出ず、名前だけで出た)。

**4. 座標を取る。**

```bash
python3 scripts/collect/fetch_coords.py
```

端末は要らない (PC のブラウザを使う)。座標が入っているエリアはスキップするので、引数なしで流せばよい。
**これを忘れると地図にピンが出ない。**

`--force` で既に座標があるエリアも取り直せる (補正式を変えたときの入れ替え用)。
`--dry-run` は Firestore に書かず値だけ表示、`--only <エリア名>...` は指定エリアだけ処理する (`--only A B` のように並べられる)。
なお全エリアを一気に流すと 7 件ごとに取りこぼしが出る (エリア固有の問題ではなく走行位置で決まる)。
失敗時はその場で 1 度取り直すが、それでも残ったエリアは `--force --only` で拾い直すこと。

**5. 確認する。**

```bash
go run ./cmd/server   # http://localhost:8080
```

`GET /api/lists` はプロセス内に 5 分キャッシュするので、起動済みのサーバではすぐに反映されない。
本番 (Cloud Run) も同じで、デプロイし直さなくても最大 5 分で出てくる。

**6. README の件数を更新する。**
[README](../README.md) の冒頭に「現在 N エリア / M リスト」と書いてあるので、増えた分を反映する。
実際の値は次で確認できる。

```bash
python3 -c "import sys; sys.path.insert(0,'scripts'); import store; \
ls=store.all_lists(); print(len(ls), len({(r['name'].rsplit(': ',1)[0], r['loc']) for r in ls}))"
```

### 前提

- 実機を adb (ワイヤレスデバッグ) で接続し、端末シリアルを `DEV` に設定する。
  ワイヤレスはポートが毎回変わるので、繋ぎ直すたびに `adb devices` で確認して更新すること。
  未設定のまま実行すると、端末を触る前にその旨を出して止まる。
- adb 操作中は端末を画面オン + ロック解除のままにする (クリップボード読み取り・スリープ対策)。
- 収集される UI dump には連絡先候補等の個人情報が混じり得るため、**dump をリポジトリやログに残さないこと。**

## データ

正データは Firestore の名前付きデータベース `restaurant-lists`。
コレクションは `lists` (収集したリスト) と `reports` (閲覧者からの報告) の 2 つ。
フィールドの定義は [`webapp-design.md`](./webapp-design.md) のデータモデルを参照。

`lists` の要点だけ再掲する。

- ドキュメント ID は `{所在地}|{リスト名}` の決定論的な値。
  一意キー (リスト名, 所在地) をそのまま ID にしているので、同期は冪等な upsert で済む。
- リスト名は Google 上の実際の名前 (「中区」「渋谷」等、全国で同名になり得る)。
- 所在地 (`loc`) は同名エリアを区別するための、都道府県から始まる住所表記。
  粒度はエリア種別で変わる (`北海道` / `愛知県名古屋市` / `東京都港区`)。
  **必須。** ドキュメント ID の一部なので空を許さない。
  区別が不要なエリアも都道府県名だけは入れる (`東京都` エリアの所在地は `東京都`)。
  この値がそのまま親のフルパスになり、フロントのツリーの階層になる。
- 座標 (`lat` / `lng`) はエリア単位の値をリスト側に非正規化して持つ。
  同一エリアでも 3 リストの中心は数 km ずれるため、トップリストの中心を代表値としている。
- フォロー中かどうかに関わらず、収集したエリア別リストをすべて記録する。
  端末のフォロー状態は持たない (端末側の操作で簡単にずれるため)。
  端末から削除したリストも残るので、URL から再フォローで復元できる。

### ファイルとして残しているもの

- [`data/seed.tsv`](../data/seed.tsv) — `fetch_missing_lists.py` の `SEED` に渡す新規エリア候補の一覧。
  試した検索語・所在地の記録を兼ねる。3 種類とも揃ったエリアの行は外し、欠けているエリアの行は残す。
- [`data/archive/`](../data/archive/) — Firestore へ移行した時点の TSV を凍結したもの。
  `share-urls.tsv` (リスト名 / 共有 URL / 所在地) と `coords.tsv` (エリア名 / 所在地 / 緯度 / 経度)。
  以後更新しない。読むのは `import_tsv.py` と `tree_check.js` だけ。

### バックアップと復旧

Firestore のスケジュールバックアップを日次で取っている (保持 7 日)。
設定済みなので、作り直すとき以外は実行しなくてよい。

```bash
gcloud firestore backups schedules create --database=restaurant-lists \
  --recurrence=daily --retention=7d
```

設定内容と取得済みのバックアップの確認。

```bash
gcloud firestore backups schedules list --database=restaurant-lists
gcloud firestore backups list --location=asia-northeast1
```

リストアは既存のデータベースに上書きできず、**新しいデータベースが作られる。**

```bash
gcloud firestore databases restore \
  --source-backup=projects/<PROJECT>/locations/asia-northeast1/backups/<BACKUP_ID> \
  --destination-database=restaurant-lists-restored
```

復旧後は `FIRESTORE_DATABASE` を新しい名前に向ける。
Cloud Run 側は `gcloud run services update --set-env-vars FIRESTORE_DATABASE=...` で切り替わる。

バックアップが失われた場合の最後の手段が [`scripts/restore/import_tsv.py`](../scripts/restore/import_tsv.py) による
`data/archive/` からの復元。
冪等で、`--dry-run` を付けると Firestore に触らず検証だけ行う。

```bash
python3 scripts/restore/import_tsv.py --dry-run   # 検証のみ
python3 scripts/restore/import_tsv.py             # 投入
```

移行時点の 571 件に戻るだけで、それ以降に増えたエリアは復旧できない。

### 収録内容

件数は [README](../README.md) の冒頭を参照 (ここにも書くと更新が二重になる)。
1 エリアにつきトップリスト / トレンド / 地元で人気 の 3 種類を収録する。

- **端末にフォローして残しているのはトップリストのみ。** トレンド / 地元で人気 は共有 URL だけを保持している。
- 3 種類そろっていないエリアがあるのは、Google 側にそのリストが存在しないため (`東京: トレンド` 等。確認済み)。
  **確認済みでも後から Google 側に追加されることがある** (`代官山町: トレンド` が該当)。
- 政令指定都市の区、同名の区 (中区・北区・南区・東区・西区・中央区・港区等)、主要都市の繁華街エリアを調査・追加済み。
  詳細な調査結果は [`missing-areas.md`](./missing-areas.md) を参照。
