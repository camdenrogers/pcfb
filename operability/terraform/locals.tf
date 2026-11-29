# Generated data: everything service-specific lives here. The other files are the same for every service.
locals {
  service         = "pcfb-backend"
  environment     = "test"
  owner           = "camdenrogers"
  tier            = "tier-2"
  folder_title    = "pcfb-backend (test)"
  datasource_uid  = "grafanacloud-prom"
  selector        = "job=\"pcfb-backend\",deployment_environment_name=\"test\""
  dashboard_title = "pcfb-backend (test)"

  # One entry per SLO. good/total are raw counter selectors.
  slos = {
    "get-a-matchup-prediction-availability" = {
      journey     = "Get a matchup prediction"
      description = "Share of requests that don't fail with a 5xx."
      target      = 0.995
      window      = "28d"
      good        = "http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\",http_response_status_code!~\"5..\"}"
      total       = "http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\"}"
    }
    "get-a-matchup-prediction-latency" = {
      journey     = "Get a matchup prediction"
      description = "Share of requests served in under 0.5 s."
      target      = 0.95
      window      = "28d"
      good        = "http_server_request_duration_seconds_bucket{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\",le=\"0.5\"}"
      total       = "http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\"}"
    }
    "browse-power-ratings-availability" = {
      journey     = "Browse power ratings"
      description = "Share of requests that don't fail with a 5xx."
      target      = 0.995
      window      = "28d"
      good        = "http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=~\"/api/model|/api/rankings|/api/teams\",http_response_status_code!~\"5..\"}"
      total       = "http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=~\"/api/model|/api/rankings|/api/teams\"}"
    }
  }

  # Multi-window, multi-burn-rate alerts: expr returns a series only while both windows burn too fast.
  burn_alerts = {
    "get-a-matchup-prediction-availability-fast-burn" = {
      slo              = "get-a-matchup-prediction-availability"
      severity         = "page"
      for_duration     = "2m"
      factor           = 14.4
      long_window      = "1h"
      short_window     = "5m"
      threshold        = "0.0720"
      lookback_seconds = 3600
      summary          = "pcfb-backend get-a-matchup-prediction-availability is burning error budget 14.4x too fast (test)"
      runbook_url      = "https://github.com/camdenrogers/pcfb/blob/HEAD/operability/runbooks/get-a-matchup-prediction-availability-fast-burn.md"
      expr             = "(1 - (sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\",http_response_status_code!~\"5..\"}[1h])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\"}[1h])))) > 0.072\nand\n(1 - (sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\",http_response_status_code!~\"5..\"}[5m])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\"}[5m])))) > 0.072"
    }
    "get-a-matchup-prediction-availability-slow-burn" = {
      slo              = "get-a-matchup-prediction-availability"
      severity         = "page"
      for_duration     = "15m"
      factor           = 6
      long_window      = "6h"
      short_window     = "30m"
      threshold        = "0.0300"
      lookback_seconds = 21600
      summary          = "pcfb-backend get-a-matchup-prediction-availability is burning error budget 6x too fast (test)"
      runbook_url      = "https://github.com/camdenrogers/pcfb/blob/HEAD/operability/runbooks/get-a-matchup-prediction-availability-slow-burn.md"
      expr             = "(1 - (sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\",http_response_status_code!~\"5..\"}[6h])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\"}[6h])))) > 0.03\nand\n(1 - (sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\",http_response_status_code!~\"5..\"}[30m])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\"}[30m])))) > 0.03"
    }
    "get-a-matchup-prediction-latency-fast-burn" = {
      slo              = "get-a-matchup-prediction-latency"
      severity         = "page"
      for_duration     = "2m"
      factor           = 14.4
      long_window      = "1h"
      short_window     = "5m"
      threshold        = "0.7200"
      lookback_seconds = 3600
      summary          = "pcfb-backend get-a-matchup-prediction-latency is burning error budget 14.4x too fast (test)"
      runbook_url      = "https://github.com/camdenrogers/pcfb/blob/HEAD/operability/runbooks/get-a-matchup-prediction-latency-fast-burn.md"
      expr             = "(1 - (sum(rate(http_server_request_duration_seconds_bucket{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\",le=\"0.5\"}[1h])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\"}[1h])))) > 0.72\nand\n(1 - (sum(rate(http_server_request_duration_seconds_bucket{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\",le=\"0.5\"}[5m])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\"}[5m])))) > 0.72"
    }
    "get-a-matchup-prediction-latency-slow-burn" = {
      slo              = "get-a-matchup-prediction-latency"
      severity         = "page"
      for_duration     = "15m"
      factor           = 6
      long_window      = "6h"
      short_window     = "30m"
      threshold        = "0.3000"
      lookback_seconds = 21600
      summary          = "pcfb-backend get-a-matchup-prediction-latency is burning error budget 6x too fast (test)"
      runbook_url      = "https://github.com/camdenrogers/pcfb/blob/HEAD/operability/runbooks/get-a-matchup-prediction-latency-slow-burn.md"
      expr             = "(1 - (sum(rate(http_server_request_duration_seconds_bucket{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\",le=\"0.5\"}[6h])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\"}[6h])))) > 0.3\nand\n(1 - (sum(rate(http_server_request_duration_seconds_bucket{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\",le=\"0.5\"}[30m])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=\"/api/predict\"}[30m])))) > 0.3"
    }
    "browse-power-ratings-availability-fast-burn" = {
      slo              = "browse-power-ratings-availability"
      severity         = "page"
      for_duration     = "2m"
      factor           = 14.4
      long_window      = "1h"
      short_window     = "5m"
      threshold        = "0.0720"
      lookback_seconds = 3600
      summary          = "pcfb-backend browse-power-ratings-availability is burning error budget 14.4x too fast (test)"
      runbook_url      = "https://github.com/camdenrogers/pcfb/blob/HEAD/operability/runbooks/browse-power-ratings-availability-fast-burn.md"
      expr             = "(1 - (sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=~\"/api/model|/api/rankings|/api/teams\",http_response_status_code!~\"5..\"}[1h])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=~\"/api/model|/api/rankings|/api/teams\"}[1h])))) > 0.072\nand\n(1 - (sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=~\"/api/model|/api/rankings|/api/teams\",http_response_status_code!~\"5..\"}[5m])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=~\"/api/model|/api/rankings|/api/teams\"}[5m])))) > 0.072"
    }
    "browse-power-ratings-availability-slow-burn" = {
      slo              = "browse-power-ratings-availability"
      severity         = "page"
      for_duration     = "15m"
      factor           = 6
      long_window      = "6h"
      short_window     = "30m"
      threshold        = "0.0300"
      lookback_seconds = 21600
      summary          = "pcfb-backend browse-power-ratings-availability is burning error budget 6x too fast (test)"
      runbook_url      = "https://github.com/camdenrogers/pcfb/blob/HEAD/operability/runbooks/browse-power-ratings-availability-slow-burn.md"
      expr             = "(1 - (sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=~\"/api/model|/api/rankings|/api/teams\",http_response_status_code!~\"5..\"}[6h])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=~\"/api/model|/api/rankings|/api/teams\"}[6h])))) > 0.03\nand\n(1 - (sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=~\"/api/model|/api/rankings|/api/teams\",http_response_status_code!~\"5..\"}[30m])) / sum(rate(http_server_request_duration_seconds_count{job=\"pcfb-backend\",deployment_environment_name=\"test\",http_request_method=\"GET\",http_route=~\"/api/model|/api/rankings|/api/teams\"}[30m])))) > 0.03"
    }
  }

  # Server health: the SDK exports metrics every 60 s even with no traffic, so a missing
  # target_info series means the process is down, not idle.
  heartbeat = {
    for_duration     = "5m"
    severity         = "page"
    summary          = "pcfb-backend has sent no telemetry for 10m (test)"
    runbook_url      = "https://github.com/camdenrogers/pcfb/blob/HEAD/operability/runbooks/not-reporting.md"
    lookback_seconds = 600
    expr             = "absent_over_time(target_info{job=\"pcfb-backend\",deployment_environment_name=\"test\"}[10m])"
  }
}
