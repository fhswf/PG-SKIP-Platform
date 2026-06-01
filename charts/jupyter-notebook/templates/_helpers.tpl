{{- define "jupyter.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "jupyter.labels" -}}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
managed-by: appforge
{{- end }}

{{- define "jupyter.selectorLabels" -}}
app.kubernetes.io/instance: {{ .Release.Name }}
app: jupyter
{{- end }}

{{- define "jupyter.basePath" -}}
/apps/{{ .Release.Namespace }}/{{ .Release.Name }}
{{- end }}
