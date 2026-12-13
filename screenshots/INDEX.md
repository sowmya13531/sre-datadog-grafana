# Screenshots – end-to-end flow (in order)

Personal details (name, email, stack name, instance ID, browser tabs, taskbar) are blurred or cropped.

## Part A – Grafana smoke test (first data arrives)
| 01 | 01_grafana_explore_metrics_shop_requests_total | Metrics (Prometheus/Mimir): shop_requests_total |
| 02 | 02_grafana_explore_logs_loki | Logs in Loki |
| 03 | 03_grafana_explore_logs_incident_errors | Error logs plus release markers |
| 04 | 04_grafana_explore_traces_tempo | Traces in Tempo |
| 05 | 05_grafana_import_dashboard | Importing the lab dashboard |
| 06 | 06_grafana_dashboard_after_smoke_test | Dashboard with first data |

## Part B – Safe alerting
| 07 | 07_grafana_contact_point_lab_blackhole | lab-blackhole contact point (webhook to nowhere) |
| 08 | 08_grafana_default_policy_delivers_to_blackhole | Default policy routes to lab-blackhole |
| 09 | 09_grafana_alert_rule_slo_fast_burn_query | Fast-burn alert rule: query and threshold 14.4 |
| 10 | 10_grafana_alert_rule_evaluation_settings | Rule evaluation settings |
| 11 | 11_grafana_alert_rule_slo_fast_burn_saved | Saved rule 1 |
| 12 | 12_grafana_alert_rule_payment_p95_saved | Saved rule 2 |

## Part C – Datadog setup
| 13 | 13_datadog_account_site_and_trial | Datadog trial account, site US1 |
| 14 | 14_datadog_new_application_key | Creating the application key |
| 15 | 15_datadog_key_scopes | Choosing key scopes |
| 16 | 16_datadog_smoke_test_logs | Smoke-test logs arriving |
| 17 | 17_datadog_monitors_created_before_run | The 4 [lab] monitors created by `apply` |

## Part D – Full incident run (python lab.py run)
Grafana side
| 18 | 18_run_grafana_normal_phase | Normal phase |
| 19 | 19_run_grafana_alert_rules_normal | Rules healthy |
| 20 | 20_run_grafana_incident_dashboard | Incident: SLO tile 81.35%, errors rising |
| 21 | 21_run_grafana_alert_rules_firing | Rules firing |
| 22 | 22_run_grafana_alert_activity | Alert activity |
| 23 | 23_run_grafana_blackhole_delivery_fails_safely | Delivery to blackhole fails harmlessly |
| 24 | 24_run_grafana_incident_and_recovery_dashboard | Rollback and recovery |

Datadog side
| 25 | 25_run_datadog_error_logs_begin | First error logs |
| 26 | 26_run_datadog_first_monitors_alert | First monitor alerts |
| 27 | 27_run_datadog_three_monitors_alert | Three alerting |
| 28 | 28_run_datadog_all_four_monitors_alert | All four alerting |
| 29 | 29_run_datadog_dashboard_during_incident | Dashboard, SLO 90.84% |
| 30 | 30_run_datadog_slo_out_of_budget | SLO out of error budget |
| 31 | 31_run_datadog_error_logs | Error logs drill-down |
