output "ecr_repository_urls" {
  value       = { for k, r in aws_ecr_repository.this : k => r.repository_url }
  description = "コンポーネント名 -> ECR リポジトリ URL(docker push 先)"
}

# GitHub Actions(cd ワークフロー)の vars.AWS_ROLE_ARN に設定する OIDC ロール ARN。
# 設定例: gh variable set AWS_ROLE_ARN --env dev --body "$(terraform output -raw github_actions_role_arn)"
output "github_actions_role_arn" {
  value       = aws_iam_role.github_ecr_push.arn
  description = "GitHub Actions が assume する ECR push ロールの ARN"
}

output "ecs_cluster_name" {
  value       = aws_ecs_cluster.this.name
  description = "ECS クラスタ名"
}
