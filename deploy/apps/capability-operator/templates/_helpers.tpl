{{- define "capability-operator.fullname" -}}
{{- default .Chart.Name .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "capability-operator.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "capability-operator.labels" -}}
{{ include "capability-operator.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/part-of: skip-platform
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{- define "capability-operator.image" -}}
{{- $repo := .Values.image.repository | default (printf "%s/capability-operator" .Values.global.image.registry) -}}
{{- printf "%s:%s" $repo (.Values.image.tag | default .Values.global.image.tag | default .Chart.AppVersion) -}}
{{- end -}}

{{- define "capability-operator.secretName" -}}
{{- .Values.secret.existingSecret | default (include "capability-operator.fullname" .) -}}
{{- end -}}

