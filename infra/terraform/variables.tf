variable "region" {
  description = "AWS region for the whole stack."
  type        = string
  default     = "us-east-1"
}

variable "name" {
  description = "Prefix for resource names."
  type        = string
  default     = "p2p-copilot"
}

variable "image_tag" {
  description = "API image tag in ECR. CI deploys by commit SHA; 'bootstrap' for the first apply."
  type        = string
  default     = "bootstrap"
}

variable "alert_email" {
  description = "Receives CloudWatch alarms and budget alerts."
  type        = string
}

variable "monthly_budget_usd" {
  description = "Budget alert threshold for the whole account."
  type        = number
  default     = 60
}

variable "cognito_domain_prefix" {
  description = "Hosted UI domain prefix (must be globally unique), e.g. p2p-copilot-yourname."
  type        = string
}

variable "github_repository" {
  description = "owner/repo allowed to deploy through GitHub Actions OIDC."
  type        = string
  default     = "ZaydSayeed/p2p-copilot-sap"
}

variable "create_github_oidc_provider" {
  description = "Set false if the account already has the GitHub OIDC provider."
  type        = bool
  default     = true
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "api_cpu" {
  type    = number
  default = 512
}

variable "api_memory" {
  type    = number
  default = 1024
}

variable "deletion_protection" {
  description = "Protect the database from deletion. Keep false for a demo you tear down."
  type        = bool
  default     = false
}
