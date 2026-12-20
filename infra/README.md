# Infrastructure: AWS with Terraform

```mermaid
flowchart LR
    U[AP clerk's browser] -->|HTTPS| CF[CloudFront]
    U -->|sign in| COG[Cognito Hosted UI]
    CF -->|/ static app| S3[(S3: web app)]
    CF -->|/api/* + secret origin header| ALB[Application Load Balancer]
    ALB --> ECS[ECS Fargate: FastAPI]
    ECS -->|verify ID token| COG
    ECS --> RDS[(RDS PostgreSQL 16 + pgvector)]
    ECS --> SM[Secrets Manager]
    ECS -->|Granite chat + embeddings| WX[IBM watsonx.ai]
    ECS --> DOCS[(S3: invoice PDFs)]
    ECS -->|logs + EMF metrics| CW[CloudWatch dashboard + alarms]
    GH[GitHub Actions] -->|OIDC, no stored keys| ECS
```

| Service | Role | Notes |
|---|---|---|
| CloudFront | One HTTPS origin for the app and the API | SPA routing by a CloudFront Function; security headers policy |
| S3 | Web app; invoice PDFs | Both private. PDFs versioned and encrypted |
| Application Load Balancer | In front of the API | Reachable only from CloudFront (managed prefix list + secret header) |
| ECS Fargate (ARM64) + ECR | FastAPI container | Circuit-breaker rollback; immutable, scanned images |
| RDS PostgreSQL 16 | Database, pgvector | Private subnets, encrypted, TLS forced, 7-day backups |
| Cognito | Sign-in and roles | No self sign-up; groups ap_clerk, ap_supervisor, procurement_manager, auditor; optional TOTP MFA |
| Secrets Manager | Database URL, watsonx.ai key | Injected at container start, never in the task definition |
| CloudWatch | Logs, dashboard, alarms | LLM latency, tokens and validity per use, via Embedded Metric Format |
| Budgets + SNS | Cost and alarm emails | Alerts at 80% of budget and on a forecast overrun |
| IAM OIDC | GitHub deploys | Only `main` of this repository can deploy |

There is no NAT gateway: API tasks get a public IP for outbound HTTPS, and their security group admits only the load balancer. That saves about $32 a month.

## Cost

Roughly **$55-65 a month** in us-east-1 while it is up: load balancer ~$17, Fargate (0.5 vCPU, 1 GB, ARM) ~$14, RDS db.t4g.micro + 20 GB ~$15, public IPv4 addresses ~$11, CloudWatch dashboard ~$3, Secrets Manager ~$1, CloudFront and S3 ~$1. IBM watsonx.ai has a free Lite plan. Run `make down` when you are not demoing.

## Deploy, step by step

1. **Accounts.** An AWS account with an admin user for the AWS CLI, and an IBM Cloud account with a watsonx.ai project (note the project ID and create an API key).
2. **Create the stack.**
   ```bash
   cp terraform/terraform.tfvars.example terraform/terraform.tfvars   # fill in your email and a domain prefix
   make init apply
   ```
   Confirm the SNS subscription email so alarms reach you.
3. **Store the watsonx.ai credentials** (outside Terraform, so they never enter the state file):
   ```bash
   aws secretsmanager put-secret-value --secret-id p2p-copilot/watsonx \
     --secret-string '{"api_key":"<IBM Cloud API key>","project_id":"<watsonx project id>"}'
   ```
4. **Connect GitHub.** Add each entry of `make outputs` → `github_variables` as a repository variable (Settings → Secrets and variables → Actions → Variables). Then run the **Deploy** workflow from the Actions tab. It builds the image, runs the database migrations as a one-off task, rolls out the service, and publishes the web app.
5. **Load demo data** (once), as a one-off task with the same network settings the workflow uses:
   ```bash
   aws ecs run-task --cluster p2p-copilot --launch-type FARGATE --task-definition p2p-copilot-api \
     --network-configuration "awsvpcConfiguration={subnets=[<ECS_SUBNETS>],securityGroups=[<ECS_SECURITY_GROUP>],assignPublicIp=ENABLED}" \
     --overrides '{"containerOverrides":[{"name":"api","command":["sh","-c","/app/.venv/bin/python -m app.db.seed --invoices 500 --reset && /app/.venv/bin/python -m app.matching && /app/.venv/bin/python -m app.ai.policy"]}]}'
   ```
6. **Add users.** For each person, create a user and put them in a group:
   ```bash
   aws cognito-idp admin-create-user --user-pool-id <user_pool_id> --username alex@example.com
   aws cognito-idp admin-add-user-to-group --user-pool-id <user_pool_id> --username alex@example.com --group-name ap_clerk
   ```
7. Open `app_url`, sign in, and work the queue. The CloudWatch dashboard (`dashboard_url`) shows traffic, errors, and LLM latency and tokens.

`make down` destroys everything, including the database.
