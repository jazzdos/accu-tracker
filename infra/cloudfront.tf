locals {
  site_origin_id = "site"
  data_origin_id = "data"

  # AWS managed cache policy "Managed-CachingOptimized"; its id is fixed and documented.
  caching_optimized_policy_id = "658327ea-f89d-4fab-a63d-7e88639e58f6"

  basic_auth_function_arns = aws_cloudfront_function.basic_auth[*].arn
}

resource "aws_cloudfront_origin_access_control" "this" {
  name                              = "accu-tracker-s3"
  description                       = "Signs CloudFront requests to the private site and data buckets."
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_function" "basic_auth" {
  count = var.public ? 0 : 1

  name    = "accu-tracker-basic-auth"
  runtime = "cloudfront-js-2.0"
  comment = "HTTP basic auth while var.public is false."
  publish = true
  code = templatefile("${path.module}/functions/basic_auth.js.tftpl", {
    credentials_base64 = base64encode(var.basic_auth_credentials)
  })
}

resource "aws_cloudfront_cache_policy" "manifest" {
  name        = "accu-tracker-manifest"
  comment     = "Short TTL so a new manifest.json shows within a minute even if an invalidation fails."
  min_ttl     = 0
  default_ttl = 60
  max_ttl     = 300

  parameters_in_cache_key_and_forwarded_to_origin {
    enable_accept_encoding_brotli = true
    enable_accept_encoding_gzip   = true

    cookies_config {
      cookie_behavior = "none"
    }
    headers_config {
      header_behavior = "none"
    }
    query_strings_config {
      query_string_behavior = "none"
    }
  }
}

resource "aws_cloudfront_distribution" "this" {
  enabled             = true
  comment             = "accu-tracker dashboard and data"
  default_root_object = "index.html"
  # Australian edge locations are only in PriceClass_All.
  price_class = "PriceClass_All"

  origin {
    origin_id                = local.site_origin_id
    domain_name              = aws_s3_bucket.site.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.this.id
  }

  origin {
    origin_id                = local.data_origin_id
    domain_name              = aws_s3_bucket.data.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.this.id
  }

  default_cache_behavior {
    target_origin_id       = local.site_origin_id
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    compress               = true
    cache_policy_id        = local.caching_optimized_policy_id

    dynamic "function_association" {
      for_each = local.basic_auth_function_arns
      content {
        event_type   = "viewer-request"
        function_arn = function_association.value
      }
    }
  }

  ordered_cache_behavior {
    path_pattern           = "/data/manifest.json"
    target_origin_id       = local.data_origin_id
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    compress               = true
    cache_policy_id        = aws_cloudfront_cache_policy.manifest.id

    dynamic "function_association" {
      for_each = local.basic_auth_function_arns
      content {
        event_type   = "viewer-request"
        function_arn = function_association.value
      }
    }
  }

  ordered_cache_behavior {
    path_pattern           = "/data/*"
    target_origin_id       = local.data_origin_id
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    compress               = true
    cache_policy_id        = local.caching_optimized_policy_id

    dynamic "function_association" {
      for_each = local.basic_auth_function_arns
      content {
        event_type   = "viewer-request"
        function_arn = function_association.value
      }
    }
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}
