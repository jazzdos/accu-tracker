variable "public" {
  type        = bool
  default     = false
  description = "When false, a CloudFront Function asks every viewer for HTTP basic auth. Set true only for the public flip."
}

variable "basic_auth_credentials" {
  type        = string
  sensitive   = true
  description = "Basic auth credentials as user:password. Pass with TF_VAR_basic_auth_credentials; never commit a value. The base64 form is rendered into the CloudFront Function code and so sits in state."

  validation {
    condition     = can(regex("^[^:]+:.+$", var.basic_auth_credentials))
    error_message = "basic_auth_credentials must have the form user:password."
  }
}

variable "site_bucket_name" {
  type        = string
  default     = "jazzdos-accu-tracker-site"
  description = "Private bucket holding the static page served at /."
}

variable "data_bucket_name" {
  type        = string
  default     = "jazzdos-accu-tracker-data"
  description = "Private, versioned bucket holding the exports served at /data/*."
}

variable "create_oidc_provider" {
  type        = bool
  default     = true
  description = "One GitHub OIDC provider per AWS account. Whichever configuration applies second sets this false and the provider is looked up instead of created; swan-wetland-change also creates one."
}

variable "alert_email" {
  type        = string
  description = "Address that receives alerts. Pass with TF_VAR_alert_email; never commit an address."

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+$", var.alert_email))
    error_message = "alert_email must look like an email address."
  }
}
