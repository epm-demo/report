# report

Report service: builds PDF sales reports.

`ReportReady` is published straight to SNS after the S3 upload, without an outbox: if publishing fails, the redelivered `ReportRequested` rebuilds the same report and publishes again.

## Tests

- Unit: `uv run pytest tests/unit`.
- Integration: `uv run pytest -m integration`. Docker must be running; testcontainers starts PostgreSQL and the SNS/SQS emulator.

## Delivery

The Lambda runs only through this pipeline; there is no local run.

- Pull requests into `develop`: lint, unit and integration tests (integration tests need Docker), coverage gate of 90%, package (requirements check and Lambda zip).
- Merges into `develop`: the same checks, then the Lambda zip artifact. The deployment to the single cloud environment is disabled until that environment exists.
- `main` is reserved for production: the same pipeline runs on every push, and the release is a manual "Run workflow" of Production. It needs a `production` environment with the `AWS_DEPLOY_ROLE_ARN`, `AWS_REGION` and `LAMBDA_FUNCTION_NAME` variables. In this demo nothing is merged into `main` yet; the path is ready.

## Deploying to AWS

- Set `REPORT_AWS_ENDPOINT_URL` to empty so calls go to real AWS instead of Moto.
- Set `REPORT_DB_SSL=true`, because RDS requires TLS.
- The SQS event source mapping needs `FunctionResponseTypes=["ReportBatchItemFailures"]`, otherwise a partially failed batch is deleted whole.
- Set `REPORT_TOPIC_ARN` explicitly; the ListTopics lookup serves the emulator in integration tests.
- A pre-signed URL stops working when the Lambda role's temporary credentials expire, so keep `REPORT_URL_TTL_SECONDS` at most a few hours.
