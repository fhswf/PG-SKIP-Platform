{{- define "skip-qdrant.name" -}}
{{- required "qdrant.fullnameOverride must be set" .Values.fullnameOverride -}}
{{- end -}}

{{- define "skip-qdrant.labels" -}}
app.kubernetes.io/name: qdrant
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: vector-database
{{- end -}}
