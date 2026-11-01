terraform {
  required_version = ">= 1.15"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 5.100.0"
    }
  }

  backend "s3" {
    bucket       = "jazzdos-accu-tracker-tfstate"
    key          = "accu-tracker/terraform.tfstate"
    region       = "ap-southeast-2"
    profile      = "accu-tracker-tf"
    use_lockfile = true
    encrypt      = true
  }
}

provider "aws" {
  region  = "ap-southeast-2"
  profile = "accu-tracker-tf"
}
