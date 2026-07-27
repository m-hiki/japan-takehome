# このファイルをコピーして実 tfvars を作成する。
#   cp example.tfvars terraform.tfvars   (terraform.tfvars は .gitignore 済み)
# もしくは -var-file=example.tfvars を編集せず -var で個別指定してもよい。

# プロジェクト識別子。ECR リポジトリ名 "<project>-batch" 等のプレフィックスになる。
# ここを変えたら .github/workflows/cd-*.yaml の ECR_REPO(CHANGE_ME-*)も揃えること。
project = "my-app"

# GitHub OIDC で ECR push を許可するリポジトリ(owner/repo 形式)。
github_repo = "my-org/my-app"

# 以下は既定値があるため通常は指定不要。必要なら上書きする。
# environment = "dev"
# aws_region  = "ap-northeast-1"
# components  = ["batch", "backend", "frontend"]
