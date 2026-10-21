{{- define "skip-api.fullname" -}}
{{- default .Chart.Name .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "skip-api.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "skip-api.labels" -}}
{{ include "skip-api.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/part-of: skip-platform
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{- define "skip-api.image" -}}
{{- $repo := .Values.image.repository | default (printf "%s/skip-api" .Values.global.image.registry) -}}
{{- printf "%s:%s" $repo (.Values.image.tag | default .Values.global.image.tag | default .Chart.AppVersion) -}}
{{- end -}}

{{- define "skip-api.secretName" -}}
{{- .Values.secret.existingSecret | default (include "skip-api.fullname" .) -}}
{{- end -}}

{{/* Öffentliche URL <scheme>://<host>.<domain>[:<port>]; Argument: (list $ "host") */}}
{{- define "skip-api.publicUrl" -}}
{{- $p := (index . 0).Values.global.platform -}}
{{- $url := printf "%s://%s.%s" $p.scheme (index . 1) $p.domain -}}
{{- if $p.port }}{{ $url = printf "%s:%v" $url $p.port }}{{ end -}}
{{- $url -}}
{{- end -}}
