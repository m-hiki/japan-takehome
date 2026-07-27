# ECS タスク共通の IAM ロール(骨組み)。
# タスク定義を追加する際に execution_role_arn / task_role_arn として参照する。
data "aws_iam_policy_document" "ecs_task_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# 実行ロール: ECR からの pull、CloudWatch Logs への出力等に使う。
resource "aws_iam_role" "execution" {
  name_prefix        = "${var.project}-exec-"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume.json
}

resource "aws_iam_role_policy_attachment" "exec_managed" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# タスクロール: アプリが AWS API を叩く場合の権限をここに追加する(既定は最小)。
resource "aws_iam_role" "task" {
  name_prefix        = "${var.project}-task-"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume.json
}

# --- スケルトン ---------------------------------------------------------------
# 例: SSM から secrets を注入する場合は execution ロールに ssm:GetParameters を付与する。
#
# resource "aws_iam_role_policy" "exec_ssm" {
#   name = "ssm-read"
#   role = aws_iam_role.execution.id
#   policy = jsonencode({
#     Version = "2012-10-17"
#     Statement = [{
#       Effect   = "Allow"
#       Action   = ["ssm:GetParameters"]
#       Resource = ["arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.current.account_id}:parameter/${var.project}/*"]
#     }]
#   })
# }
