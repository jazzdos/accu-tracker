locals {
  github_subject = "repo:jazzdos@33918812/accu-tracker@1438708517:ref:refs/heads/main"

  github_oidc_provider_arn = (
    var.create_oidc_provider
    ? aws_iam_openid_connect_provider.github[0].arn
    : data.aws_iam_openid_connect_provider.github[0].arn
  )
}

# Uploader for the monthly export job. Least privilege: put objects under data/ and invalidate
# this distribution, nothing else. The access key is created by hand in the console so the
# secret never enters Terraform state.
resource "aws_iam_user" "uploader" {
  name = "accu-tracker-uploader"
}

resource "aws_iam_user_policy" "uploader" {
  name = "publish-data"
  user = aws_iam_user.uploader.name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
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
  })
}

# GitHub allows one OIDC provider per AWS account. Whichever configuration applies second sets
# create_oidc_provider = false and the existing provider is looked up.
resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 1 : 0

  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 0 : 1

  url = "https://token.actions.githubusercontent.com"
}

# Deploy role for GitHub Actions. The trust is pinned to one repository and the main branch,
# with a literal subject so no wildcard can widen it.
# GitHub issues immutable subjects for this repository, so the owner and repository ids are part of
# the subject: repo:<owner>@<owner id>/<repo>@<repo id>:ref:refs/heads/main.
resource "aws_iam_role" "deploy" {
  name = "accu-tracker-deploy"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Federated = local.github_oidc_provider_arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
            "token.actions.githubusercontent.com:sub" = local.github_subject
          }
        }
      },
    ]
  })
}

# The deploy role publishes the static site only; the data bucket is the uploader's.
resource "aws_iam_role_policy" "deploy" {
  name = "publish-site"
  role = aws_iam_role.deploy.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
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
  })
}
