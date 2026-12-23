{{- define "wissensassistent.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Release name alone: the platform names releases app-<id> (36 chars), and
appending the chart name would push Service and StatefulSet names past the
63 char limit.
*/}}
{{- define "wissensassistent.fullname" -}}
{{- default .Release.Name .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/* Model name as the configured provider expects it. */}}
{{- define "wissensassistent.model" -}}
{{- $model := required (printf "capabilities.%s.parameters.model is required" .capability) (dig .capability "parameters" "model" "" .root.Values.capabilities) }}
{{- if eq (dig .section "provider" "" .root.Values.config) "litellm" }}
{{- printf "litellm_proxy/%s" $model }}
{{- else }}
{{- $model }}
{{- end }}
{{- end }}

{{/* config.yaml of ingest and retrieval: fixed config plus the user's configuration. */}}
{{- define "wissensassistent.config" -}}
{{- $config := deepCopy .Values.config }}
{{- $configuration := .Values.configuration }}
{{- $_ := set $config.embedding "model" (include "wissensassistent.model" (dict "root" . "capability" "embedding" "section" "embedding")) }}
{{- $_ := set $config.llm "model" (include "wissensassistent.model" (dict "root" . "capability" "llm" "section" "llm")) }}
{{- $_ := set $config.ingest "source_type" $configuration.source }}
{{- $_ := set $config.ingest "chunk_size" $configuration.chunkSize }}
{{- $_ := set $config.retrieval "top_k" $configuration.topK }}
{{- $_ := set $config.retrieval "system_prompt" $configuration.systemPrompt }}
{{- toYaml $config }}
{{- end }}

{{- define "wissensassistent.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
app.kubernetes.io/name: {{ include "wissensassistent.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "wissensassistent.selectorLabels" -}}
app.kubernetes.io/name: {{ include "wissensassistent.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{- define "wissensassistent.secretName" -}}
{{- default (include "wissensassistent.fullname" .) .Values.secrets.existingSecret }}
{{- end }}

{{- define "wissensassistent.qdrantUrl" -}}
{{- if .Values.qdrant.enabled }}
{{- printf "http://%s-qdrant:%v" (include "wissensassistent.fullname" .) .Values.qdrant.service.port }}
{{- else }}
{{- required "qdrant.externalUrl is required when qdrant.enabled is false" .Values.qdrant.externalUrl }}
{{- end }}
{{- end }}

{{- define "wissensassistent.configChecksum" -}}
checksum/config: {{ include (print $.Template.BasePath "/configmap.yaml") . | sha256sum }}
checksum/secret: {{ include (print $.Template.BasePath "/secret.yaml") . | sha256sum }}
{{- end }}

{{/* Endpoint and key of the model gateway, for embeddings and LLM alike. */}}
{{- define "wissensassistent.gatewayEnv" -}}
{{- with .Values.gateway }}
{{- if .existingSecret }}
{{- $secret := .existingSecret }}
{{- $keys := .keys }}
{{- range $section := list "EMBEDDING" "LLM" }}
- name: {{ $section }}__API_BASE
  valueFrom:
    secretKeyRef:
      name: {{ $secret }}
      key: {{ $keys.endpoint }}
- name: {{ $section }}__API_KEY
  valueFrom:
    secretKeyRef:
      name: {{ $secret }}
      key: {{ $keys.apiKey }}
{{- end }}
{{- end }}
{{- end }}
{{- end }}

{{- define "wissensassistent.waitForQdrant" -}}
- name: wait-for-qdrant
  image: "{{ .Values.waitForQdrant.image.repository }}:{{ .Values.waitForQdrant.image.tag }}"
  imagePullPolicy: {{ .Values.waitForQdrant.image.pullPolicy }}
  env:
    - name: VECTOR_STORE__QDRANT__URL
      value: {{ include "wissensassistent.qdrantUrl" . | quote }}
  command:
    - sh
    - -c
    - until wget -q -O /dev/null "$VECTOR_STORE__QDRANT__URL/readyz"; do echo "waiting for qdrant"; sleep 2; done
{{- end }}
