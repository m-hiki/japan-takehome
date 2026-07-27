variable "project" {
  type        = string
  description = "プロジェクト識別子。ECR リポジトリ名やロール名のプレフィックスに使う(例: my-app)。"
  # テンプレートのためプロジェクト固有値。example.tfvars を参考に実 tfvars で指定する。
}

variable "environment" {
  type        = string
  default     = "dev"
  description = "環境名(dev / prod など)。タグ付けに利用。"
}

variable "aws_region" {
  type        = string
  default     = "ap-northeast-1"
  description = "リソースを作成する AWS リージョン。"
}

variable "github_repo" {
  type        = string
  description = "GitHub OIDC で ECR push を許可するリポジトリ(owner/repo 形式。例: my-org/my-app)。"
  # テンプレートのためプロジェクト固有値。example.tfvars を参考に実 tfvars で指定する。
}

variable "components" {
  type        = list(string)
  default     = ["batch", "backend", "frontend"]
  description = "ECR リポジトリを作成するコンポーネント一覧。各コンポーネントごとに <project>-<component> のリポジトリを作る。"
}
