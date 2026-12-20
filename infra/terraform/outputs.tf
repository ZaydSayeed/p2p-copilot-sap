output "app_url" {
  description = "Open this to use the app."
  value       = "https://${aws_cloudfront_distribution.web.domain_name}"
}

output "dashboard_url" {
  value = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards/dashboard/${var.name}"
}

# Values for the GitHub repository variables used by the deploy workflow.
output "github_variables" {
  value = {
    AWS_REGION              = var.region
    AWS_DEPLOY_ROLE_ARN     = aws_iam_role.deploy.arn
    ECR_REPOSITORY          = aws_ecr_repository.api.name
    ECS_CLUSTER             = aws_ecs_cluster.main.name
    ECS_SERVICE             = aws_ecs_service.api.name
    ECS_TASK_FAMILY         = aws_ecs_task_definition.api.family
    ECS_SUBNETS             = join(",", aws_subnet.public[*].id)
    ECS_SECURITY_GROUP      = aws_security_group.api.id
    WEB_BUCKET              = aws_s3_bucket.web.bucket
    CLOUDFRONT_DISTRIBUTION = aws_cloudfront_distribution.web.id
  }
}

output "cognito" {
  value = {
    user_pool_id = aws_cognito_user_pool.main.id
    client_id    = aws_cognito_user_pool_client.web.id
    hosted_ui    = "https://${aws_cognito_user_pool_domain.main.domain}.auth.${var.region}.amazoncognito.com"
  }
}
