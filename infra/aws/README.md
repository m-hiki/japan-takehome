# infra/aws (Terraform)

テンプレートプロジェクトの AWS インフラ骨組み。ECR / ECS クラスタ / GitHub OIDC 認証を
最小構成で定義する。サービスやタスク定義など、プロジェクト固有のリソースは各プロジェクトで追加する。

## 作成されるリソース

- **ECR リポジトリ** (`ecr.tf`): `components` 変数の各コンポーネントごとに `<project>-<component>`
  (例: `my-app-batch` / `my-app-backend` / `my-app-frontend`)。push 時スキャン有効、
  タグ無しイメージは 7 日で期限切れ。
- **ECS クラスタ** (`ecs.tf`): Fargate / Container Insights 有効。サービス・タスク定義はスケルトン
  (コメントアウト)なので、プロジェクトごとに追加する。
- **GitHub OIDC** (`github_oidc.tf`): OIDC provider と、GitHub Actions が assume する ECR push 専用
  IAM ロール。長期アクセスキー不要。
- **IAM** (`iam.tf`): ECS タスク実行ロール / タスクロールの共通スケルトン。
- **ネットワーク** (`network.tf`): 新規 VPC は作らず、アカウント既定の VPC / サブネットを参照。

## 前提

- Terraform >= 1.6
- AWS 認証情報(名前付きプロファイル推奨)。例: `export AWS_PROFILE=your-profile`
- デフォルト VPC が存在するアカウント(`network.tf` が参照する)

## セットアップ手順

1. 変数ファイルを用意する(`terraform.tfvars` は `.gitignore` 済み。`example.tfvars` を複製):

   ```sh
   cp example.tfvars terraform.tfvars
   # terraform.tfvars を編集し、少なくとも project / github_repo を設定する
   ```

2. State backend を設定する(任意だが推奨)。`versions.tf` の `backend "s3"` ブロックの
   コメントを外し、事前に作成した S3 バケット名と key を埋める。

3. 初期化 / plan / apply:

   ```sh
   terraform init
   terraform plan
   terraform apply
   ```

## 変更が必要な変数

| 変数          | 説明                                              | 例               |
| ------------- | ------------------------------------------------- | ---------------- |
| `project`     | ECR / ロール名のプレフィックス                    | `my-app`         |
| `github_repo` | OIDC で ECR push を許可するリポジトリ(owner/repo) | `my-org/my-app`  |

`environment` / `aws_region` / `components` は既定値があるため通常は変更不要
(リージョン既定は `ap-northeast-1`)。

## GitHub Actions (cd ワークフロー) との連携

`.github/workflows/cd-*.yaml` は GitHub OIDC で ECR へ push する。連携には 2 点の設定が必要。

1. **`AWS_ROLE_ARN` を GitHub Environment に設定する**

   `apply` 後、OIDC ロールの ARN を GitHub の Environment 変数に登録する。
   dev / prod それぞれの Environment に設定すること。

   ```sh
   gh variable set AWS_ROLE_ARN --env dev  --body "$(terraform output -raw github_actions_role_arn)"
   gh variable set AWS_ROLE_ARN --env prod --body "$(terraform output -raw github_actions_role_arn)"
   ```

2. **`ECR_REPO` 名を `project` に合わせる**

   cd ワークフローの `env.ECR_REPO` は初期値 `CHANGE_ME-batch` / `CHANGE_ME-backend` /
   `CHANGE_ME-frontend`。`project` を `my-app` にしたら、各ワークフローの `ECR_REPO` を
   `my-app-batch` のように揃える(`CHANGE_ME` を `project` の値に置換)。
   ここが一致しないと push 先リポジトリが存在せず CD が失敗する。

## 出力 (outputs)

- `ecr_repository_urls`: コンポーネント名 -> ECR リポジトリ URL のマップ
- `github_actions_role_arn`: cd の `vars.AWS_ROLE_ARN` に設定するロール ARN
- `ecs_cluster_name`: ECS クラスタ名
