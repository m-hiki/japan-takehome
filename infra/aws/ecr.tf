# コンポーネントごとに ECR リポジトリを作成する。
# リポジトリ名は "${var.project}-<component>"(例: my-app-batch)。
# GitHub Actions の cd ワークフロー(env.ECR_REPO)はこの名前を参照するため、
# project を変えたらワークフロー側の ECR_REPO も揃えること(README 参照)。
resource "aws_ecr_repository" "this" {
  for_each = toset(var.components)

  name                 = "${var.project}-${each.value}"
  image_tag_mutability = "MUTABLE"

  # push 時に脆弱性スキャンを実行する。
  image_scanning_configuration {
    scan_on_push = true
  }
}

# タグ無しイメージ(古い latest 差し替え等で残る dangling image)を期限切れにする。
resource "aws_ecr_lifecycle_policy" "this" {
  for_each = aws_ecr_repository.this

  repository = each.value.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "タグ無しイメージを 7 日で削除"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = 7
        }
        action = { type = "expire" }
      },
    ]
  })
}
