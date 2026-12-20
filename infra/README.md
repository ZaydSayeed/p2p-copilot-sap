# Infrastructure

Terraform for the AWS deployment (Phase 7):

| Service | Purpose |
|---|---|
| ECS Fargate + ECR | FastAPI backend container |
| RDS PostgreSQL + pgvector | Application database and vector search |
| S3 + CloudFront | Invoice PDF storage and frontend hosting |
| Cognito | Authentication and roles (AP clerk, procurement manager, auditor) |
| Secrets Manager | watsonx.ai and SAP API keys |
| CloudWatch | Logs, dashboard, LLM latency and cost metrics, alarms |

Deploys run from GitHub Actions using OIDC (no long-lived AWS keys). `make down` in this folder tears the stack down to control cost.
