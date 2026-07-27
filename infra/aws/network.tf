# 軽量構成: 新規 VPC は作らず、アカウント既定の VPC / サブネットを参照する。
# 本格的なネットワーク分離が必要になったら、各プロジェクトで VPC を定義してここを差し替える。
data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
  # 各 AZ の既定(パブリック・自動割当)サブネットのみに限定する。
  filter {
    name   = "default-for-az"
    values = ["true"]
  }
}
