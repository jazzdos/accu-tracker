# Offline checks of the uploader user and the GitHub Actions deploy role with a mock aws provider.
# Every run uses command = plan, so these tests make no AWS call.
# override_during = plan makes the overridden ids and ARNs known at plan time, so
# assertions can compare references. Assertions name single attributes, never whole
# resource objects, and the policies are built with jsonencode (an
# aws_iam_policy_document data source returns a random string under the mock).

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
    values = {
      id          = "EMOCKDIST"
      arn         = "arn:aws:cloudfront::123456789012:distribution/EMOCKDIST"
      domain_name = "emockdist.cloudfront.net"
    }
  }

  override_resource {
    target = aws_iam_openid_connect_provider.github
    values = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
  }

  override_resource {
    target = aws_iam_role.deploy
    values = { arn = "arn:aws:iam::123456789012:role/accu-tracker-deploy" }
  }

  override_data {
    target = data.aws_iam_openid_connect_provider.github
    values = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
  }
}

variables {
  basic_auth_credentials = "mock-user:mock-password"
  alert_email            = "mock@example.invalid"
}

run "access" {
  command = plan

  variables {
    create_oidc_provider = true
  }

  assert {
    condition = jsondecode(aws_iam_user_policy.uploader.policy).Statement == [
      {
        Sid      = "PutDataObjects"
        Effect   = "Allow"
        Action   = "s3:PutObject"
        Resource = "${aws_s3_bucket.data.arn}/data/*"
      },
      {
        Sid      = "InvalidateDistribution"
        Effect   = "Allow"
        Action   = "cloudfront:CreateInvalidation"
        Resource = aws_cloudfront_distribution.this.arn
      },
    ]
    error_message = "the uploader may only s3:PutObject under the data bucket's data/ prefix and create invalidations on this distribution"
  }

  assert {
    condition     = length(jsondecode(aws_iam_role.deploy.assume_role_policy).Statement) == 1
    error_message = "the deploy role trust policy must have exactly one statement"
  }

  assert {
    condition     = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Action == "sts:AssumeRoleWithWebIdentity"
    error_message = "the deploy role must be assumable only with sts:AssumeRoleWithWebIdentity"
  }

  assert {
    condition     = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Principal.Federated == aws_iam_openid_connect_provider.github[0].arn
    error_message = "the deploy role must trust only the GitHub OIDC provider"
  }

  assert {
    condition     = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == "repo:jazzdos@33918812/accu-tracker@1438708517:ref:refs/heads/main"
    error_message = "the deploy role must trust only the main branch of jazzdos/accu-tracker, with no wildcard"
  }

  assert {
    condition     = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:aud"] == "sts.amazonaws.com"
    error_message = "the deploy role must require the sts.amazonaws.com audience"
  }

  assert {
    condition = jsondecode(aws_iam_role_policy.deploy.policy).Statement == [
      {
        Sid      = "WriteSiteObjects"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = "${aws_s3_bucket.site.arn}/*"
      },
      {
        Sid      = "ListSiteBucket"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.site.arn
      },
      {
        Sid      = "InvalidateDistribution"
        Effect   = "Allow"
        Action   = "cloudfront:CreateInvalidation"
        Resource = aws_cloudfront_distribution.this.arn
      },
    ]
    error_message = "the deploy role may only write and list the site bucket and create invalidations on this distribution; it must not name the data bucket"
  }

  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 1
    error_message = "create_oidc_provider = true must create the GitHub OIDC provider"
  }
}

run "reuse_existing_oidc_provider" {
  command = plan

  variables {
    create_oidc_provider = false
  }

  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0
    error_message = "create_oidc_provider = false must not create a GitHub OIDC provider"
  }

  assert {
    condition     = length(data.aws_iam_openid_connect_provider.github) == 1
    error_message = "create_oidc_provider = false must look up the existing GitHub OIDC provider"
  }

  assert {
    condition     = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Principal.Federated == data.aws_iam_openid_connect_provider.github[0].arn
    error_message = "the deploy role must trust the looked-up OIDC provider"
  }
}

run "budget_and_outputs" {
  command = plan

  assert {
    condition     = aws_budgets_budget.cost.budget_type == "COST"
    error_message = "the budget must track cost"
  }

  assert {
    condition     = aws_budgets_budget.cost.limit_amount == "5"
    error_message = "the budget limit must be 5"
  }

  assert {
    condition     = aws_budgets_budget.cost.limit_unit == "USD"
    error_message = "the budget limit must be in USD"
  }

  assert {
    condition     = aws_budgets_budget.cost.time_unit == "MONTHLY"
    error_message = "the budget must reset monthly"
  }

  assert {
    condition     = length(aws_budgets_budget.cost.notification) == 2
    error_message = "the budget must have exactly two notifications"
  }

  assert {
    condition     = toset([for n in aws_budgets_budget.cost.notification : n.notification_type]) == toset(["ACTUAL", "FORECASTED"])
    error_message = "the budget must notify on both ACTUAL and FORECASTED spend"
  }

  assert {
    condition     = alltrue([for n in aws_budgets_budget.cost.notification : n.threshold == 100])
    error_message = "every budget notification must trigger at a threshold of 100"
  }

  assert {
    condition     = alltrue([for n in aws_budgets_budget.cost.notification : n.threshold_type == "PERCENTAGE"])
    error_message = "every budget notification threshold must be a percentage"
  }

  assert {
    condition     = alltrue([for n in aws_budgets_budget.cost.notification : n.comparison_operator == "GREATER_THAN"])
    error_message = "every budget notification must use GREATER_THAN"
  }

  assert {
    condition     = alltrue([for n in aws_budgets_budget.cost.notification : contains(n.subscriber_email_addresses, var.alert_email)])
    error_message = "every budget notification must email var.alert_email"
  }

  assert {
    condition     = output.deploy_role_arn == "arn:aws:iam::123456789012:role/accu-tracker-deploy"
    error_message = "deploy_role_arn must output the deploy role ARN"
  }

  assert {
    condition     = output.site_bucket == var.site_bucket_name
    error_message = "site_bucket must output the site bucket name"
  }

  assert {
    condition     = output.distribution_id == "EMOCKDIST"
    error_message = "distribution_id must output the CloudFront distribution id"
  }

  assert {
    condition     = output.distribution_domain == "emockdist.cloudfront.net"
    error_message = "distribution_domain must output the CloudFront domain name"
  }
}

run "alert_email_must_look_like_an_address" {
  command = plan

  variables {
    alert_email = "not-an-address"
  }

  expect_failures = [var.alert_email]
}
