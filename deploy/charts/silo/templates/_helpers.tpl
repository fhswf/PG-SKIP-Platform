{{- define "skip-silo.name" -}}
{{- required "silo.fullnameOverride must be set" .Values.fullnameOverride -}}
{{- end -}}

{{- define "skip-silo.labels" -}}
app.kubernetes.io/name: silo
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: object-storage
{{- end -}}
