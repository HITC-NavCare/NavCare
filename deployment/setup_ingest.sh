#!/usr/bin/env bash
# Deploy the hourly ER-snapshot job and its Cloud Scheduler trigger. Safe to re-run.
#
#   deployment/setup_ingest.sh                   deploy the job, set up the schedule, run once
#   deployment/setup_ingest.sh --load-hospitals  also load data/hospitals.csv into `hospitals`
#
# Run from the repo root, in Cloud Shell or any bash with gcloud logged in.
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${REGION:-northamerica-northeast1}"
JOB="navcare-ingest"
SCHEDULER_JOB="navcare-ingest-hourly"
SCHEDULE="50 * * * *"  # MSSS publishes at :45
TIME_ZONE="America/Toronto"
SERVICE_ACCOUNT="navcare-run@${PROJECT_ID}.iam.gserviceaccount.com"
RUN_URI="https://run.googleapis.com/v2/projects/${PROJECT_ID}/locations/${REGION}/jobs/${JOB}:run"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "No project: set PROJECT_ID or run 'gcloud config set project ...'." >&2
  exit 1
fi
echo "Project ${PROJECT_ID}, region ${REGION}"

gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com cloudscheduler.googleapis.com firestore.googleapis.com \
  --project "${PROJECT_ID}"

# 1. The job: same image as the API, running the ingestion module as navcare-run
#    (navcare-run needs roles/datastore.user).
gcloud run jobs deploy "${JOB}" \
  --project "${PROJECT_ID}" --region "${REGION}" \
  --source . \
  --service-account "${SERVICE_ACCOUNT}" \
  --command python --args="-m,app.integrations.ingestion" \
  --labels app=navcare \
  --task-timeout 300 --max-retries 1

# 2. Let navcare-run start the job (needs permission to set IAM on the job, e.g. Owner).
gcloud run jobs add-iam-policy-binding "${JOB}" \
  --project "${PROJECT_ID}" --region "${REGION}" \
  --member "serviceAccount:${SERVICE_ACCOUNT}" \
  --role roles/run.invoker

# 3. The hourly trigger: create it, or update it if it already exists.
SCHEDULER_ARGS=(
  --project "${PROJECT_ID}" --location "${REGION}"
  --schedule "${SCHEDULE}" --time-zone "${TIME_ZONE}"
  --http-method POST --uri "${RUN_URI}"
  --oauth-service-account-email "${SERVICE_ACCOUNT}"
)
if gcloud scheduler jobs describe "${SCHEDULER_JOB}" \
     --project "${PROJECT_ID}" --location "${REGION}" >/dev/null 2>&1; then
  gcloud scheduler jobs update http "${SCHEDULER_JOB}" "${SCHEDULER_ARGS[@]}"
else
  gcloud scheduler jobs create http "${SCHEDULER_JOB}" "${SCHEDULER_ARGS[@]}"
fi

# 4. Optional one-off: load data/hospitals.csv into `hospitals`.
if [[ "${1:-}" == "--load-hospitals" ]]; then
  gcloud run jobs execute "${JOB}" --project "${PROJECT_ID}" --region "${REGION}" --wait \
    --args="-m,app.integrations.load_hospitals"
fi

# 5. Run the trigger once to check the whole chain.
gcloud scheduler jobs run "${SCHEDULER_JOB}" --project "${PROJECT_ID}" --location "${REGION}"
echo "Triggered ${SCHEDULER_JOB}. Check: gcloud run jobs executions list --job ${JOB} --region ${REGION}"