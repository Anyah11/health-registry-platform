terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

data "aws_caller_identity" "current" {}

resource "aws_kms_key" "phi_key" {
  description             = "${var.project_name}-${var.jurisdiction_code}-phi-kms"
  deletion_window_in_days = 30
  enable_key_rotation     = true
}

resource "aws_s3_bucket" "study_repository" {
  bucket = "${var.project_name}-${var.jurisdiction_code}-data-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_versioning" "study_repo_versioning" {
  bucket = aws_s3_bucket.study_repository.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "study_repo_sse" {
  bucket = aws_s3_bucket.study_repository.id
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.phi_key.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "study_repo_block_public" {
  bucket                  = aws_s3_bucket.study_repository.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket" "audit_logs" {
  bucket              = "${var.project_name}-${var.jurisdiction_code}-audit-${data.aws_caller_identity.current.account_id}"
  object_lock_enabled = true
}

resource "aws_cloudtrail" "phi_data_trail" {
  name                          = "${var.project_name}-${var.jurisdiction_code}-audit-trail"
  s3_bucket_name                = aws_s3_bucket.audit_logs.id
  include_global_service_events = false
  is_multi_region_trail         = false
  enable_log_file_validation    = true

  event_selector {
    read_write_type           = "All"
    include_management_events = true

    data_resource {
      type   = "AWS::S3::Object"
      values = ["${aws_s3_bucket.study_repository.arn}/"]
    }
  }
}