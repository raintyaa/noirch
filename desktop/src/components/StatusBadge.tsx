export interface StatusBadgeProps {
  status: string;
}

function toneForStatus(status: string): "blue" | "green" | "amber" | "red" | "neutral" {
  switch (status.toLowerCase()) {
    case "running":
    case "queued":
    case "active":
    case "open":
      return "blue";
    case "completed":
    case "approved":
    case "done":
    case "ok":
      return "green";
    case "waiting_approval":
    case "pending":
    case "paused":
    case "limit_reached":
      return "amber";
    case "failed":
    case "cancelled":
    case "rejected":
    case "error":
      return "red";
    default:
      return "neutral";
  }
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const tone = toneForStatus(status);
  const label = status.replace(/_/g, " ");
  return <span className={`status-badge status-badge--${tone}`}>{label}</span>;
}
