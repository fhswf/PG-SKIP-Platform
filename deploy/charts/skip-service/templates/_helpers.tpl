{{- define "skip-service.fullname" -}}
{{- default .Release.Name .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "skip-service.selectorLabels" -}}
app.kubernetes.io/name: {{ .Release.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "skip-service.labels" -}}
{{ include "skip-service.selectorLabels" . }}
{{- with .Values.appVersion }}
app.kubernetes.io/version: {{ . | quote }}
{{- end }}
app.kubernetes.io/part-of: skip-platform
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{- define "skip-service.image" -}}
{{- $repo := .Values.image.repository | default (printf "%s/%s" .Values.global.image.registry .Release.Name) -}}
{{- printf "%s:%s" $repo (.Values.image.tag | default .Values.global.image.tag | default .Values.appVersion | toString) -}}
{{- end -}}

{{- define "skip-service.secretName" -}}
{{- .Values.secret.existingSecret | default (include "skip-service.fullname" .) -}}
{{- end -}}

{{/* Wahr, wenn der Container ein Secret per envFrom bekommt. */}}
{{- define "skip-service.hasSecret" -}}
{{- if or .Values.secret.existingSecret .Values.secret.data }}true{{ end -}}
{{- end -}}

{{/* Öffentliche URL <scheme>://<host>.<domain>[:<port>]; Argument: (list $ "host") */}}
{{- define "skip-service.publicUrl" -}}
{{- $p := (index . 0).Values.global.platform -}}
{{- $url := printf "%s://%s.%s" $p.scheme (index . 1) $p.domain -}}
{{- if $p.port }}{{ $url = printf "%s:%v" $url $p.port }}{{ end -}}
{{- $url -}}
{{- end -}}

{{/* Cluster-interne URL eines Dienstes im Infrastruktur-Namespace; Argument: (list $ "service") */}}
{{- define "skip-service.infraUrl" -}}
{{- printf "http://%s.%s.svc.cluster.local" (index . 1) (index . 0).Values.global.infraNamespace -}}
{{- end -}}
