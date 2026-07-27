provider "aws" {
  region = var.aws_region

  # 全リソースへ共通タグを自動付与する。コスト配分や環境識別に利用。
  default_tags {
    tags = {
      Project     = var.project
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

# 適用先アカウントの確認等に使う。
data "aws_caller_identity" "current" {}
