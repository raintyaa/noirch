import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Search } from "lucide-react";
import { detectModelProvider, providerLabel } from "../utils/format";
import { useContainWheelScroll } from "../utils/scroll";

export interface ModelPickerProps {
  id?: string;
  ariaLabel: string;
  value: string;
  models: string[];
  allowDefault?: boolean;
  defaultLabel?: string;
  disabled?: boolean;
  compact?: boolean;
  placement?: "top" | "bottom";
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
  placement = "bottom",
  onChange,
}: ModelPickerProps) {
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const searchRef = useRef<HTMLInputElement | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  useContainWheelScroll(listRef, compact && open);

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

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleOutside = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
        setFilter("");
      }
    };
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        setFilter("");
      }
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  useEffect(() => {
    if (open && searchRef.current) {
      searchRef.current.focus();
    }
  }, [open]);

  if (compact) {
    const activeLabel = value.trim() || defaultLabel;
    const activeProvider = value.trim() ? detectModelProvider(value) : "custom";
    const showSearch = models.length > 5;

    return (
      <div className="model-popover-root" ref={rootRef}>
        <button
          id={id}
          type="button"
          className={`model-trigger ${open ? "model-trigger--open" : ""}`}
          aria-label={ariaLabel}
          aria-haspopup="listbox"
          aria-expanded={open}
          disabled={disabled}
          title={activeLabel}
          onClick={() => setOpen((prev) => !prev)}
        >
          {value.trim() && (
            <span
              className={`provider-dot provider-dot--${activeProvider}`}
              aria-hidden="true"
              title={providerLabel(activeProvider)}
            />
          )}
          <span className="model-trigger-label">{activeLabel}</span>
          <ChevronDown size={12} className="model-trigger-chevron" aria-hidden="true" />
        </button>

        {open && (
          <div
            className={`model-popover model-popover--${placement}`}
            role="listbox"
            aria-label={ariaLabel}
            onWheel={(e) => e.stopPropagation()}
          >
            {showSearch && (
              <div className="model-popover-search">
                <Search size={12} className="model-search-icon" aria-hidden="true" />
                <input
                  ref={searchRef}
                  type="search"
                  className="model-search-input"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                  placeholder={`Search ${models.length} models...`}
                  aria-label={`Filter ${ariaLabel}`}
                />
              </div>
            )}

            <div ref={listRef} className="model-popover-list">
              {allowDefault && (
                <button
                  type="button"
                  role="option"
                  aria-selected={!value.trim()}
                  className={`model-option ${!value.trim() ? "model-option--active" : ""}`}
                  onClick={() => {
                    onChange("");
                    setOpen(false);
                    setFilter("");
                  }}
                >
                  <span className="model-option-main">
                    <span className="model-option-name">{defaultLabel}</span>
                  </span>
                  {!value.trim() && <Check size={12} aria-hidden="true" />}
                </button>
              )}

              {options.length === 0 ? (
                <div className="model-option-empty">No matching models</div>
              ) : (
                options.map((model) => {
                  const selected = value.trim() === model;
                  const prov = detectModelProvider(model);
                  return (
                    <button
                      key={model}
                      type="button"
                      role="option"
                      aria-selected={selected}
                      className={`model-option ${selected ? "model-option--active" : ""}`}
                      onClick={() => {
                        onChange(model);
                        setOpen(false);
                        setFilter("");
                      }}
                    >
                      <span className="model-option-main">
                        <span
                          className={`provider-dot provider-dot--${prov}`}
                          aria-hidden="true"
                        />
                        <span className="model-option-name">{model}</span>
                      </span>
                      {selected && <Check size={12} aria-hidden="true" />}
                    </button>
                  );
                })
              )}
            </div>
          </div>
        )}
      </div>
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
