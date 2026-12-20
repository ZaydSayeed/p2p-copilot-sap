# Sign-in with Amazon Cognito. Each app role is a Cognito group; the API reads the
# group from the verified ID token (app/api/auth.py).

resource "aws_cognito_user_pool" "main" {
  name                     = var.name
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  mfa_configuration        = "OPTIONAL"
  software_token_mfa_configuration {
    enabled = true
  }
  admin_create_user_config {
    allow_admin_create_user_only = true # no self sign-up: an admin adds AP staff
  }
  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = false
    temporary_password_validity_days = 3
  }
  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }
}

locals {
  roles = {
    ap_clerk            = "Verifies invoices and works the exceptions queue; releases below $1,000"
    ap_supervisor       = "Releases any block, including fraud-risk blocks (policy 5.2)"
    procurement_manager = "Owns purchase orders, contract prices and supplier relationships"
    auditor             = "Read-only access to everything, including the AI call log"
  }
}

resource "aws_cognito_user_group" "roles" {
  for_each     = local.roles
  name         = each.key
  description  = each.value
  user_pool_id = aws_cognito_user_pool.main.id
}

resource "aws_cognito_user_pool_domain" "main" {
  domain       = var.cognito_domain_prefix
  user_pool_id = aws_cognito_user_pool.main.id
}

resource "aws_cognito_user_pool_client" "web" {
  name                                 = "${var.name}-web"
  user_pool_id                         = aws_cognito_user_pool.main.id
  generate_secret                      = false # browser app: authorization code + PKCE
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = ["https://${aws_cloudfront_distribution.web.domain_name}/", "http://localhost:5173/"]
  logout_urls                          = ["https://${aws_cloudfront_distribution.web.domain_name}/", "http://localhost:5173/"]
  explicit_auth_flows                  = ["ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_USER_SRP_AUTH"]
  prevent_user_existence_errors        = "ENABLED"
  id_token_validity                    = 60
  access_token_validity                = 60
  refresh_token_validity               = 12
  token_validity_units {
    id_token      = "minutes"
    access_token  = "minutes"
    refresh_token = "hours"
  }
}
