import { useId } from "react";
import { detectModelProvider, type ModelProvider, providerLabel } from "../utils/format";

export type AvatarSize = "xs" | "sm" | "md" | "lg";

export interface AgentAvatarProps {
  agentId: string;
  name?: string;
  model?: string;
  provider?: ModelProvider;
  size?: AvatarSize;
  active?: boolean;
  title?: string;
}

const SIZE_PX: Record<AvatarSize, number> = {
  xs: 22,
  sm: 26,
  md: 30,
  lg: 36,
};

function ProviderGlyph({
  provider,
  initial,
  gradientId,
}: {
  provider: ModelProvider;
  initial: string;
  gradientId: string;
}) {
  switch (provider) {
    case "gemini":
      return (
        <svg viewBox="0 0 24 24" aria-hidden="true" className="agent-avatar-svg">
          <defs>
            <linearGradient id={gradientId} x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#DEC27A" />
              <stop offset="100%" stopColor="#6BB59F" />
            </linearGradient>
          </defs>
          <path
            d="M12 3.2C12.5 8.1 15.9 11.5 20.8 12C15.9 12.5 12.5 15.9 12 20.8C11.5 15.9 8.1 12.5 3.2 12C8.1 11.5 11.5 8.1 12 3.2Z"
            fill={`url(#${gradientId})`}
          />
        </svg>
      );
    case "claude":
      return (
        <svg viewBox="0 0 24 24" aria-hidden="true" className="agent-avatar-svg">
          <g stroke="#E18864" strokeWidth="1.9" strokeLinecap="round">
            <line x1="12" y1="4" x2="12" y2="20" />
            <line x1="4" y1="12" x2="20" y2="12" />
            <line x1="6.3" y1="6.3" x2="17.7" y2="17.7" />
            <line x1="17.7" y1="6.3" x2="6.3" y2="17.7" />
            <line x1="9" y1="4.7" x2="15" y2="19.3" />
            <line x1="4.7" y1="9" x2="19.3" y2="15" />
          </g>
        </svg>
      );
    case "openai":
      return (
        <svg viewBox="0 0 24 24" aria-hidden="true" className="agent-avatar-svg">
          <path
            d="M12 4.5a3.5 3.5 0 0 1 3.1 1.9 3.5 3.5 0 0 1 4.1 3.7 3.5 3.5 0 0 1-.8 4.4 3.5 3.5 0 0 1-3.3 4.5 3.5 3.5 0 0 1-3.1 1.5 3.5 3.5 0 0 1-3.1-1.9 3.5 3.5 0 0 1-4.1-3.7 3.5 3.5 0 0 1 .8-4.4 3.5 3.5 0 0 1 3.3-4.5A3.5 3.5 0 0 1 12 4.5Z"
            fill="none"
            stroke="#73B88C"
            strokeWidth="1.65"
            strokeLinejoin="round"
          />
          <polygon
            points="12,8.6 15,10.3 15,13.7 12,15.4 9,13.7 9,10.3"
            fill="none"
            stroke="#73B88C"
            strokeWidth="1.4"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "deepseek":
      return (
        <svg viewBox="0 0 24 24" aria-hidden="true" className="agent-avatar-svg">
          <path
            d="M4.5 14.2c1.7-3.4 4.3-5.2 7.2-5.2 2.2 0 4 .9 5.5 2.4l2.3-.9-.8 2.4c.5 1.1.3 2.5-.6 3.5-1.5 1.7-4 2.4-7.1 2.4-3.3 0-5.4-1.3-6.5-4.6Z"
            fill="none"
            stroke="#82A4CC"
            strokeWidth="1.65"
            strokeLinejoin="round"
          />
          <circle cx="14.3" cy="12.3" r="1" fill="#82A4CC" />
        </svg>
      );
    case "zai":
      return (
        <svg viewBox="0 0 24 24" aria-hidden="true" className="agent-avatar-svg">
          <polygon
            points="12,4 19,12 12,20 5,12"
            fill="none"
            stroke="#C792BC"
            strokeWidth="1.65"
            strokeLinejoin="round"
          />
          <path
            d="M8.8 10h6.4L8.8 14h6.4"
            fill="none"
            stroke="#C792BC"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    default:
      return <span className="agent-avatar-monogram">{initial}</span>;
  }
}

export function AgentAvatar({
  agentId,
  name,
  model = "",
  provider,
  size = "md",
  active = false,
  title,
}: AgentAvatarProps) {
  const gradientId = useId();
  const resolvedProvider = provider ?? detectModelProvider(model);
  const initial = (name?.trim() || agentId.trim() || "A").slice(0, 1).toUpperCase();
  const px = SIZE_PX[size];
  const label = title ?? `@${agentId} (${providerLabel(resolvedProvider)})`;

  return (
    <span
      className={`agent-avatar agent-avatar--${resolvedProvider} agent-avatar--${size}`}
      style={{ width: px, height: px }}
      title={label}
      data-provider={resolvedProvider}
      aria-label={label}
    >
      <ProviderGlyph provider={resolvedProvider} initial={initial} gradientId={gradientId} />
      {active && <span className="agent-avatar-dot" aria-hidden="true" />}
    </span>
  );
}
