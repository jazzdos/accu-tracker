variable "state_bucket_name" {
  type        = string
  default     = "jazzdos-accu-tracker-tfstate"
  description = "Name of the Terraform state bucket; must equal the bucket in infra/versions.tf."
}
