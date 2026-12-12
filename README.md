# Health Research Registry & Multi-Region Data Platform

A role-based clinical and epidemiology data registry built with Flask and paired with reference AWS Terraform modules for **PHIPA (Ontario)** and **PIPEDA (Federal)** compliance, regional data residency (`CA`, `AU`, `CH`), and file-level access auditing.

## Key Capabilities
- **Role-Based Access Control (RBAC):** Individual accounts (`ADMIN` and jurisdiction-scoped `RESEARCHER` roles) preventing unauthorized cross-border data access.
- **Multi-Jurisdiction Data Routing:** Tags and routes study cohorts to dedicated regional AWS planes (`ca-central-1` Montreal, `ap-southeast-2` Sydney, `eu-central-2` Zurich).
- **Longitudinal Observation Tracking:** Records time-series survey/clinical metrics per de-identified participant with automated progression plots.
- **PHIPA / PIPEDA Audit Trail:** Logs authentication events, individual record views, metric submissions, and dataset exports with timestamps and user attribution.
- **Structured CSV Export:** One-click dataset export ready for downstream analysis in R, Python, or SAS.

## AWS Production Architecture (`terraform/`)
- **Regional Isolation:** Parameterized Terraform configuration (`terraform/main.tf`) enforcing region-pinned S3 repositories (`ca-central-1`, `ap-southeast-2`, `eu-central-2`).
- **Encryption at Rest & In Transit:** Customer-managed **AWS KMS** keys with automatic rotation and blocked public access.
- **Tamper-Resistant Access Auditing:** **AWS CloudTrail S3 Data Events** shipped to an **S3 Object Lock** audit bucket to record every object read, write, and export.
- **Analytic Environment Integration:** Designed to feed private-subnet **RStudio Server / JupyterLab** workspaces inside the same VPC so researchers analyze data without local PHI downloads.

## Quick Start (Local Evaluation)

1. **Clone the repository**
   ```bash
   git clone [https://github.com/Anyah11/health-registry-platform.git](https://github.com/Anyah11/health-registry-platform.git)
   cd health-registry-platform