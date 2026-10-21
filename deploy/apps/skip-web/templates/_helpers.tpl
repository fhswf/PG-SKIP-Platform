{{- define "skip-web.fullname" -}}
{{- default .Chart.Name .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "skip-web.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "skip-web.labels" -}}
{{ include "skip-web.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/part-of: skip-platform
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{- define "skip-web.image" -}}
{{- $repo := .Values.image.repository | default (printf "%s/skip-web" .Values.global.image.registry) -}}
{{- printf "%s:%s" $repo (.Values.image.tag | default .Values.global.image.tag | default .Chart.AppVersion) -}}
{{- end -}}

{{- define "skip-web.secretName" -}}
{{- .Values.secret.existingSecret | default (include "skip-web.fullname" .) -}}
{{- end -}}

{{/* Öffentliche URL <scheme>://<host>.<domain>[:<port>]; Argument: (list $ "host") */}}
{{- define "skip-web.publicUrl" -}}
{{- $p := (index . 0).Values.global.platform -}}
{{- $url := printf "%s://%s.%s" $p.scheme (index . 1) $p.domain -}}
{{- if $p.port }}{{ $url = printf "%s:%v" $url $p.port }}{{ end -}}
{{- $url -}}
{{- end -}}
