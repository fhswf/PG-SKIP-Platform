{{/* Öffentliche URL <scheme>://<host>.<domain>[:<port>]; Argument: (list $ "host") */}}
{{- define "platform-config.publicUrl" -}}
{{- $p := (index . 0).Values.global.platform -}}
{{- $url := printf "%s://%s.%s" $p.scheme (index . 1) $p.domain -}}
{{- if $p.port }}{{ $url = printf "%s:%v" $url $p.port }}{{ end -}}
{{- $url -}}
{{- end -}}
