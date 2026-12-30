export interface StatusBadgeProps {
  status: string;
}

function toneForStatus(status: string): "info" | "sage" | "amber" | "crimson" | "neutral" {
  switch (status.toLowerCase()) {
    case "running":
    case "queued":
    case "active":
    case "open":
    case "lead":
      return "info";
    case "completed":
    case "approved":
    case "done":
    case "ok":
      return "sage";
    case "waiting_approval":
    case "pending":
    case "paused":
    case "limit_reached":
    case "file_write":
    case "shell_exec":
      return "amber";
    case "failed":
    case "cancelled":
    case "rejected":
    case "error":
      return "crimson";
    default:
      return "neutral";
  }
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const tone = toneForStatus(status);
  const label = status.replace(/_/g, " ");
  return <span className={`status-badge status-badge--${tone}`}>{label}</span>;
}
