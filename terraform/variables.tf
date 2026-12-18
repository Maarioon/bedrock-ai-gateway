variable "region" {
  type    = string
  default = "us-east-1"
}

variable "model_id" {
  type        = string
  default     = "us.anthropic.claude-3-5-sonnet-20241022-v2:0"
  description = "Bedrock model or inference profile ID."
}

variable "foundation_model_id" {
  type        = string
  default     = "anthropic.claude-3-5-sonnet-20241022-v2:0"
  description = "Underlying foundation model that the inference profile routes to."
}

variable "throttle_rate" {
  type    = number
  default = 10
}

variable "throttle_burst" {
  type    = number
  default = 20
}
