{{/*
Release name alone: the platform names releases app-<id> (36 chars), so
suffixed resource names stay below the 63 char limit.
*/}}
{{- define "jupyter.fullname" -}}
{{- default .Release.Name .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "jupyter.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "jupyter.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "jupyter.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{- define "jupyter.variant" -}}
{{- $variant := .Values.configuration.variant }}
{{- toYaml (required (printf "unknown variant %q" $variant) (get .Values.variants $variant)) }}
{{- end }}

{{- define "jupyter.size" -}}
{{- $size := .Values.configuration.size }}
{{- toYaml (required (printf "unknown size %q" $size) (get .Values.sizes $size)) }}
{{- end }}
