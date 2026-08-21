/**
 * 低值守工作台的告警分层与工作量摘要。
 * Author: Rahab
 */

export type AlertWorkload = "decision" | "review" | "automated" | "closed";

export interface AlertState {
  severity: string;
  status: string;
}

export interface AlertWorkloadSummary {
  decisions: number;
  reviews: number;
  automated: number;
  closed: number;
}

export function classifyEventAlert(alert: AlertState): AlertWorkload {
  if (alert.status === "resolved" || alert.status === "false_positive") {
    return "closed";
  }
  if (alert.severity === "critical") return "decision";
  if (alert.severity === "high") return "review";
  return "automated";
}

export function summarizeEventAlerts(
  alerts: AlertState[],
): AlertWorkloadSummary {
  const summary: AlertWorkloadSummary = {
    decisions: 0,
    reviews: 0,
    automated: 0,
    closed: 0,
  };
  for (const alert of alerts) {
    const workload = classifyEventAlert(alert);
    if (workload === "decision") summary.decisions += 1;
    else if (workload === "review") summary.reviews += 1;
    else if (workload === "automated") summary.automated += 1;
    else summary.closed += 1;
  }
  return summary;
}
