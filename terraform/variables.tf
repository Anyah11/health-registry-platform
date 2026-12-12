variable "project_name" {
  type    = string
  default = "health-registry-platform"
}

variable "aws_region" {
  description = "Target jurisdiction AWS region: ca-central-1 (CA), ap-southeast-2 (AU), or eu-central-2 (CH)"
  type        = string
  default     = "ca-central-1"

  validation {
    condition     = contains(["ca-central-1", "ap-southeast-2", "eu-central-2"], var.aws_region)
    error_message = "Region must be pinned to an approved study jurisdiction (CA, AU, or CH)."
  }
}

variable "jurisdiction_code" {
  type    = string
  default = "ca"
}