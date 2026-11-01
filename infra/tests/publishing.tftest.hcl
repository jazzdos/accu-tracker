# Offline checks of the buckets, distribution and basic auth with a mock aws provider.
# Every run uses command = plan; agents never run a real plan or apply.
# override_during = plan makes the overridden ids and ARNs known at plan time, so
# assertions can compare references. Assertions name attributes, never whole resource
# objects: a failing assertion that renders an aws_s3_bucket object crashes
# Terraform 1.15.8 ("value has marks, so it cannot be serialized as JSON").

mock_provider "aws" {
  override_during = plan

  override_resource {
    target = aws_s3_bucket.site
    values = {
      id                          = "mock-site"
      arn                         = "arn:aws:s3:::mock-site"
      bucket_regional_domain_name = "mock-site.s3.ap-southeast-2.amazonaws.com"
    }
  }

  override_resource {
    target = aws_s3_bucket.data
    values = {
      id                          = "mock-data"
      arn                         = "arn:aws:s3:::mock-data"
      bucket_regional_domain_name = "mock-data.s3.ap-southeast-2.amazonaws.com"
    }
  }

  override_resource {
    target = aws_cloudfront_origin_access_control.this
    values = { id = "EMOCKOAC" }
  }

  override_resource {
    target = aws_cloudfront_function.basic_auth
    values = { arn = "arn:aws:cloudfront::123456789012:function/accu-tracker-basic-auth" }
  }

  override_resource {
    target = aws_cloudfront_cache_policy.manifest
    values = { id = "mock-manifest-policy" }
  }

  override_resource {
    target = aws_cloudfront_distribution.this
    values = { arn = "arn:aws:cloudfront::123456789012:distribution/EMOCKDIST" }
  }
}

variables {
  basic_auth_credentials = "mock-user:mock-password"
  alert_email            = "mock@example.invalid"
}

run "private" {
  command = plan

  variables {
    public = false
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.site.block_public_acls &&
      aws_s3_bucket_public_access_block.site.block_public_policy &&
      aws_s3_bucket_public_access_block.site.ignore_public_acls &&
      aws_s3_bucket_public_access_block.site.restrict_public_buckets
    )
    error_message = "the site bucket must block all public access"
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.data.block_public_acls &&
      aws_s3_bucket_public_access_block.data.block_public_policy &&
      aws_s3_bucket_public_access_block.data.ignore_public_acls &&
      aws_s3_bucket_public_access_block.data.restrict_public_buckets
    )
    error_message = "the data bucket must block all public access"
  }

  assert {
    condition     = aws_s3_bucket_versioning.data.versioning_configuration[0].status == "Enabled"
    error_message = "data bucket versioning must be Enabled"
  }

  assert {
    condition = (
      aws_cloudfront_origin_access_control.this.origin_access_control_origin_type == "s3" &&
      aws_cloudfront_origin_access_control.this.signing_behavior == "always" &&
      aws_cloudfront_origin_access_control.this.signing_protocol == "sigv4"
    )
    error_message = "the OAC must sign every S3 request with sigv4"
  }

  assert {
    condition = length(aws_cloudfront_distribution.this.origin) == 2 && alltrue([
      for o in aws_cloudfront_distribution.this.origin :
      o.origin_access_control_id == aws_cloudfront_origin_access_control.this.id
    ])
    error_message = "both origins must use the OAC"
  }

  assert {
    condition = (
      one([for o in aws_cloudfront_distribution.this.origin : o.domain_name if o.origin_id == "site"]) == aws_s3_bucket.site.bucket_regional_domain_name &&
      one([for o in aws_cloudfront_distribution.this.origin : o.domain_name if o.origin_id == "data"]) == aws_s3_bucket.data.bucket_regional_domain_name
    )
    error_message = "origin site must be the site bucket and origin data the data bucket"
  }

  assert {
    condition     = aws_cloudfront_distribution.this.default_cache_behavior[0].target_origin_id == "site"
    error_message = "the default behaviour must target the site bucket"
  }

  assert {
    condition = (
      aws_cloudfront_distribution.this.ordered_cache_behavior[1].path_pattern == "/data/*" &&
      aws_cloudfront_distribution.this.ordered_cache_behavior[1].target_origin_id == "data"
    )
    error_message = "the /data/* behaviour must target the data bucket"
  }

  assert {
    condition = (
      aws_cloudfront_distribution.this.ordered_cache_behavior[0].path_pattern == "/data/manifest.json" &&
      aws_cloudfront_distribution.this.ordered_cache_behavior[0].target_origin_id == "data" &&
      aws_cloudfront_distribution.this.ordered_cache_behavior[0].cache_policy_id == aws_cloudfront_cache_policy.manifest.id &&
      aws_cloudfront_cache_policy.manifest.max_ttl <= 300
    )
    error_message = "/data/manifest.json must come before /data/* and use the short-TTL manifest cache policy"
  }

  assert {
    condition = alltrue([
      for b in concat(aws_cloudfront_distribution.this.default_cache_behavior, aws_cloudfront_distribution.this.ordered_cache_behavior) :
      b.viewer_protocol_policy == "redirect-to-https"
    ])
    error_message = "every behaviour must redirect HTTP to HTTPS"
  }

  assert {
    condition     = aws_cloudfront_distribution.this.viewer_certificate[0].cloudfront_default_certificate
    error_message = "the distribution must use the default CloudFront certificate"
  }

  assert {
    condition = alltrue([
      for b in concat(aws_cloudfront_distribution.this.default_cache_behavior, aws_cloudfront_distribution.this.ordered_cache_behavior) :
      length(b.function_association) == 1 && alltrue([
        for f in b.function_association :
        f.event_type == "viewer-request" && f.function_arn == aws_cloudfront_function.basic_auth[0].arn
      ])
    ])
    error_message = "with public = false every behaviour must have the basic auth function on viewer-request"
  }

  assert {
    condition = (
      aws_cloudfront_function.basic_auth[0].runtime == "cloudfront-js-2.0" &&
      aws_cloudfront_function.basic_auth[0].publish
    )
    error_message = "the basic auth function must be published on cloudfront-js-2.0"
  }

  assert {
    condition     = strcontains(aws_cloudfront_function.basic_auth[0].code, "Basic ${base64encode(var.basic_auth_credentials)}")
    error_message = "the function code must hold the rendered credential from var.basic_auth_credentials"
  }

  assert {
    condition = jsondecode(aws_s3_bucket_policy.site.policy).Statement == [{
      Sid       = "AllowCloudFrontServicePrincipalReadOnly"
      Effect    = "Allow"
      Principal = { Service = "cloudfront.amazonaws.com" }
      Action    = "s3:GetObject"
      Resource  = "${aws_s3_bucket.site.arn}/*"
      Condition = { StringEquals = { "AWS:SourceArn" = aws_cloudfront_distribution.this.arn } }
    }]
    error_message = "the site bucket policy must grant only s3:GetObject, only to CloudFront, only for this distribution"
  }

  assert {
    condition = jsondecode(aws_s3_bucket_policy.data.policy).Statement == [{
      Sid       = "AllowCloudFrontServicePrincipalReadOnly"
      Effect    = "Allow"
      Principal = { Service = "cloudfront.amazonaws.com" }
      Action    = "s3:GetObject"
      Resource  = "${aws_s3_bucket.data.arn}/*"
      Condition = { StringEquals = { "AWS:SourceArn" = aws_cloudfront_distribution.this.arn } }
    }]
    error_message = "the data bucket policy must grant only s3:GetObject, only to CloudFront, only for this distribution"
  }
}

run "public" {
  command = plan

  variables {
    public = true
  }

  assert {
    condition     = length(aws_cloudfront_function.basic_auth) == 0
    error_message = "with public = true no basic auth function may exist"
  }

  assert {
    condition = alltrue([
      for b in concat(aws_cloudfront_distribution.this.default_cache_behavior, aws_cloudfront_distribution.this.ordered_cache_behavior) :
      length(b.function_association) == 0
    ])
    error_message = "with public = true no behaviour may have a function association"
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.site.restrict_public_buckets &&
      aws_s3_bucket_public_access_block.data.restrict_public_buckets
    )
    error_message = "the buckets stay private when the site is public; only the auth function goes"
  }
}

run "credentials_must_be_user_colon_password" {
  command = plan

  variables {
    basic_auth_credentials = "password-without-a-user"
  }

  expect_failures = [var.basic_auth_credentials]
}
