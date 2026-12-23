{{/*
Release name alone: the platform names releases app-<id> (36 chars), so
suffixed resource names stay below the 63 char limit.
*/}}
{{- define "ai-chat.fullname" -}}
{{- default .Release.Name .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "ai-chat.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "ai-chat.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "ai-chat.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/* Claim einer Capability, z. B. <release>-llm */}}
{{- define "ai-chat.claimName" -}}
{{- printf "%s-%s" (include "ai-chat.fullname" .root) .name }}
{{- end }}

{{/* Secret des llm-inference-Providers zum Claim (api-key, endpoint) */}}
{{- define "ai-chat.credentials" -}}
{{- printf "%s-credentials" (include "ai-chat.claimName" .) }}
{{- end }}
