output "deploy_role_arn" {
  value       = aws_iam_role.deploy.arn
  description = "ARN of the role GitHub Actions assumes to deploy the site."
}

output "site_bucket" {
  value       = aws_s3_bucket.site.bucket
  description = "Name of the private bucket holding the static page."
}

output "distribution_id" {
  value       = aws_cloudfront_distribution.this.id
  description = "CloudFront distribution id, used for cache invalidations."
}

output "distribution_domain" {
  value       = aws_cloudfront_distribution.this.domain_name
  description = "CloudFront domain name serving the site."
}
