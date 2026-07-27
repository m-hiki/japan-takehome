terraform {
  # Terraform 本体の必須バージョン。ローカル/CI で揃えること。
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # State はプロジェクトごとに S3 バケットで管理する想定。
  # バケットは事前に CLI 等で作成し、プロジェクト単位で key を分ける。
  # 実際に使う際は以下のコメントを外して値を埋める(値はプロジェクト固有なのでここには置かない)。
  #
  # backend "s3" {
  #   bucket  = "tfstate-<aws_account_id>"        # 事前作成した state 用バケット
  #   key     = "<project>/terraform.tfstate"     # プロジェクトごとにプレフィックスで分離
  #   region  = "ap-northeast-1"
  #   encrypt = true
  # }
}
