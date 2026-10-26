{{- define "skip-postgres.name" -}}
{{- required "postgres.fullnameOverride must be set" .Values.fullnameOverride -}}
{{- end -}}

{{- define "skip-postgres.labels" -}}
app.kubernetes.io/name: postgres
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: database
{{- end -}}
