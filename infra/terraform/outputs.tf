output "app_public_ip" {
  value = aws_instance.app.public_ip
}

output "artifacts_bucket" {
  value = aws_s3_bucket.artifacts.id
}

output "db_endpoint" {
  value = aws_db_instance.postgres.address
}

output "db_secret_arn" {
  description = "Secrets Manager secret holding the generated DB master password."
  value       = aws_db_instance.postgres.master_user_secret[0].secret_arn
}
