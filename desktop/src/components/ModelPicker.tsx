import { useMemo, useState } from "react";

export interface ModelPickerProps {
  id?: string;
  ariaLabel: string;
  value: string;
  models: string[];
  allowDefault?: boolean;
  defaultLabel?: string;
  disabled?: boolean;
  compact?: boolean;
  onChange: (model: string) => void;
}

export function ModelPicker({
  id,
  ariaLabel,
  value,
  models,
  allowDefault = false,
  defaultLabel = "Agent default",
  disabled = false,
  compact = false,
  onChange,
}: ModelPickerProps) {
  const [filter, setFilter] = useState("");

  const options = useMemo(() => {
    const seen = new Set<string>();
    const combined: string[] = [];

    const trimmedCurrent = value.trim();
    if (trimmedCurrent && !seen.has(trimmedCurrent)) {
      seen.add(trimmedCurrent);
      combined.push(trimmedCurrent);
    }

    const needle = filter.trim().toLowerCase();
    for (const model of models) {
      if (seen.has(model)) {
        continue;
      }
      if (needle && !model.toLowerCase().includes(needle)) {
        continue;
      }
      seen.add(model);
      combined.push(model);
    }
    return combined;
  }, [models, value, filter]);

  if (compact) {
    return (
      <select
        id={id}
        aria-label={ariaLabel}
        className="model-select model-select--compact"
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      >
        {allowDefault && <option value="">{defaultLabel}</option>}
        {options.map((model) => (
          <option key={model} value={model}>
            {model}
          </option>
        ))}
      </select>
    );
  }

  return (
    <div className="model-picker">
      {models.length > 0 && (
        <input
          type="search"
          className="text-input"
          aria-label={`Filter ${ariaLabel}`}
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder={`Search ${models.length} 9Router models (e.g. claude, gemini, deepseek)...`}
          disabled={disabled}
        />
      )}
      <select
        id={id}
        aria-label={ariaLabel}
        className="text-input model-select"
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      >
        {allowDefault && <option value="">{defaultLabel}</option>}
        {options.map((model) => (
          <option key={model} value={model}>
            {model}
          </option>
        ))}
      </select>
      <input
        type="text"
        className="text-input"
        aria-label={`Custom route ID for ${ariaLabel}`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="Or type exact route ID (e.g. provider/model)"
        disabled={disabled}
      />
    </div>
  );
}
