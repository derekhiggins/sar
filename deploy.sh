#!/bin/bash
# Deploy SAR (Simple Agent Runner) as a CronJob on OpenShift.
# Usage: ./deploy.sh
#
# Required env vars (will prompt if missing):
#   GH_TOKEN       - GitHub PAT for gh CLI
#   JIRA_EMAIL     - Jira user email
#   JIRA_API_TOKEN - Jira API token
#   LLM_BASE_URL   - LLM endpoint (e.g. https://ogx.apps.int.prod-stable-spoke1-dc-iad2.itup.redhat.com)
#   LLM_API_KEY    - LLM API key (set to "not-needed" if none required)

set -euo pipefail

IMAGE="${IMAGE:-quay.io/higginsd/imagehost:SAR}"
NAMESPACE="${NAMESPACE:-$(oc project -q)}"
SCHEDULE="${SCHEDULE:-0 */12 * * *}"
CONFIG_DIR="${CONFIG_DIR:-.}"

echo "Deploying SAR to ${NAMESPACE}"
echo "  Image:    ${IMAGE}"
echo "  Schedule: ${SCHEDULE}"
echo "  Config:   ${CONFIG_DIR}"
echo

# Check required env vars
for var in GH_TOKEN JIRA_EMAIL JIRA_API_TOKEN LLM_BASE_URL LLM_API_KEY; do
    if [ -z "${!var:-}" ]; then
        echo "ERROR: ${var} is not set" >&2
        exit 1
    fi
done

# Create/update secret
oc create secret generic sar-secrets \
    --from-literal=GH_TOKEN="${GH_TOKEN}" \
    --from-literal=JIRA_EMAIL="${JIRA_EMAIL}" \
    --from-literal=JIRA_API_TOKEN="${JIRA_API_TOKEN}" \
    --from-literal=LLM_BASE_URL="${LLM_BASE_URL}" \
    --from-literal=LLM_API_KEY="${LLM_API_KEY}" \
    --dry-run=client -o yaml | oc apply -f -

# Create/update configmap from agents.yaml and tools/
oc create configmap sar-config \
    --from-file="${CONFIG_DIR}/agents.yaml" \
    --dry-run=client -o yaml | oc apply -f -

# Tools go in a separate configmap (one file per tool)
tool_args=""
for f in "${CONFIG_DIR}"/tools/*.py; do
    [ -f "$f" ] && tool_args="${tool_args} --from-file=$f"
done
if [ -n "${tool_args}" ]; then
    oc create configmap sar-tools ${tool_args} \
        --dry-run=client -o yaml | oc apply -f -
fi

# Apply CronJob
oc apply -f - <<'EOF'
apiVersion: batch/v1
kind: CronJob
metadata:
  name: sar
spec:
  schedule: "0 */12 * * *"
  concurrencyPolicy: Forbid
  successfulJobsHistoryLimit: 3
  failedJobsHistoryLimit: 3
  jobTemplate:
    spec:
      activeDeadlineSeconds: 900
      backoffLimit: 0
      template:
        spec:
          restartPolicy: Never
          containers:
            - name: sar
              image: quay.io/higginsd/imagehost:SAR
              envFrom:
                - secretRef:
                    name: sar-secrets
              volumeMounts:
                - name: config
                  mountPath: /app/config/agents.yaml
                  subPath: agents.yaml
                  readOnly: true
                - name: tools
                  mountPath: /app/config/tools
                  readOnly: true
          volumes:
            - name: config
              configMap:
                name: sar-config
            - name: tools
              configMap:
                name: sar-tools
EOF

echo
echo "Done. CronJob 'sar' deployed."
echo "  oc get cronjob sar"
echo "  oc create job sar-manual --from=cronjob/sar   # trigger manually"
echo "  oc logs job/sar-manual                        # check output"
