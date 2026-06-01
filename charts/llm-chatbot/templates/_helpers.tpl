{{- define "llm-chatbot.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "llm-chatbot.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "llm-chatbot.name" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels stamped on every resource.
*/}}
{{- define "llm-chatbot.labels" -}}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
managed-by: appforge
{{- end }}

{{/*
Selector labels per component.
Usage: {{ include "llm-chatbot.selectorLabels" (dict "component" "ollama" "root" .) }}
*/}}
{{- define "llm-chatbot.selectorLabels" -}}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app: {{ .component }}
{{- end }}

{{/*
Namespace — falls back to Release.Namespace.
*/}}
{{- define "llm-chatbot.namespace" -}}
{{- .Release.Namespace }}
{{- end }}
