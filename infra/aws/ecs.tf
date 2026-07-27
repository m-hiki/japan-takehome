# ECS クラスタ(骨組み)。サービス/タスク定義は各プロジェクトで追加する前提。
resource "aws_ecs_cluster" "this" {
  name = var.project

  # Container Insights を有効化(メトリクス収集)。
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

# Fargate をデフォルトのキャパシティプロバイダにする。
resource "aws_ecs_cluster_capacity_providers" "this" {
  cluster_name       = aws_ecs_cluster.this.name
  capacity_providers = ["FARGATE", "FARGATE_SPOT"]

  default_capacity_provider_strategy {
    capacity_provider = "FARGATE"
    weight            = 1
  }
}

# アプリのログ出力先(タスク定義の awslogs ドライバから参照する想定)。
resource "aws_cloudwatch_log_group" "this" {
  name              = "/ecs/${var.project}"
  retention_in_days = 30
}

# --- 以下はスケルトン(コメントアウト) ---------------------------------------
# 実際のサービス/タスク定義は各プロジェクトの要件に応じて追加する。
# execution_role_arn / task_role_arn は iam.tf のロールを参照できる。
#
# resource "aws_ecs_task_definition" "backend" {
#   family                   = "${var.project}-backend"
#   requires_compatibilities = ["FARGATE"]
#   network_mode             = "awsvpc"
#   cpu                      = "256"
#   memory                   = "512"
#   execution_role_arn       = aws_iam_role.execution.arn
#   task_role_arn            = aws_iam_role.task.arn
#
#   container_definitions = jsonencode([
#     {
#       name      = "backend"
#       image     = "${aws_ecr_repository.this["backend"].repository_url}:latest"
#       essential = true
#       logConfiguration = {
#         logDriver = "awslogs"
#         options = {
#           "awslogs-group"         = aws_cloudwatch_log_group.this.name
#           "awslogs-region"        = var.aws_region
#           "awslogs-stream-prefix" = "backend"
#         }
#       }
#     }
#   ])
# }
#
# resource "aws_ecs_service" "backend" {
#   name            = "${var.project}-backend"
#   cluster         = aws_ecs_cluster.this.id
#   task_definition = aws_ecs_task_definition.backend.arn
#   desired_count   = 1
#   launch_type     = "FARGATE"
#
#   network_configuration {
#     subnets          = data.aws_subnets.default.ids
#     assign_public_ip = true
#   }
# }
