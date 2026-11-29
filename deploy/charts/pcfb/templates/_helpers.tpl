{{- define "pcfb.labels" -}}
app: pcfb
env: {{ required "env is required" .Values.env }}
{{- end }}

{{- define "pcfb.image" -}}
{{ .root.Values.image.registry }}/{{ .name }}:{{ required "image.tag is required" .root.Values.image.tag }}
{{- end }}

{{- define "pcfb.backendEnv" -}}
- name: AUTO_BOOTSTRAP
  value: "false"
- name: REFRESH_INTERVAL_HOURS
  value: "0"
- name: HISTORY_SEASONS
  value: {{ .Values.historySeasons | quote }}
- name: OTEL_SERVICE_NAME
  value: "pcfb-backend"
- name: OTEL_RESOURCE_ATTRIBUTES
  value: "deployment.environment.name={{ .Values.env }}"
- name: OTEL_EXPORTER_OTLP_ENDPOINT
  value: "https://otlp-gateway-prod-us-east-6.grafana.net/otlp"
- name: OTEL_EXPORTER_OTLP_PROTOCOL
  value: "http/protobuf"
- name: OTEL_EXPORTER_OTLP_HEADERS
  valueFrom:
    secretKeyRef:
      name: otel-exporter-otlp-headers
      key: OTEL_EXPORTER_OTLP_HEADERS
      optional: true
- name: OTEL_TRACES_EXPORTER
  value: "otlp"
- name: OTEL_METRICS_EXPORTER
  value: "otlp"
- name: OTEL_LOGS_EXPORTER
  value: "otlp"
- name: OTEL_METRIC_EXPORT_INTERVAL
  value: "60000"
- name: OTEL_SEMCONV_STABILITY_OPT_IN
  value: "http"
- name: OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED
  value: "true"
- name: OTEL_PYTHON_EXCLUDED_URLS
  value: "api/health"
{{- end }}

{{- define "pcfb.backendSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
runAsNonRoot: true
runAsUser: 10001
capabilities: {drop: [ALL]}
seccompProfile: {type: RuntimeDefault}
{{- end }}
