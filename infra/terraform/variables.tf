variable "project_name" {
  description = "Project prefix for all cloud resources"
  type        = string
  default     = "paypulse"
}

variable "environment" {
  description = "Deployment environment (dev, prod)"
  type        = string
  default     = "dev"
}

variable "aws_region" {
  description = "Primary AWS region (Singapore)"
  type        = string
  default     = "ap-southeast-1"
}

variable "use_localstack" {
  description = "Route AWS API calls to local LocalStack container when true"
  type        = bool
  default     = false
}