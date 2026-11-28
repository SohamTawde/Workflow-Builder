import { useRef } from "react";

export type Theme = "light" | "dark";

export interface Appearance {
  theme: Theme;
  onToggleTheme: () => void;
}

export function ThemeButton({ theme, onToggleTheme }: Appearance) {
  const label = theme === "light" ? "Switch to dark mode" : "Switch to light mode";
  return <button type="button" className="theme-button" aria-label={label} title={label} onClick={onToggleTheme}>
    <span aria-hidden="true">{theme === "light" ? "☾" : "☀"}</span>
  </button>;
}

export function tabId(group: string, value: string) {
  return group + "-tab-" + value;
}

export function panelId(group: string, value: string) {
  return group + "-panel-" + value;
}

export function Tabs<Value extends string>({ group, label, tabs, value, onChange }: {
  group: string;
  label: string;
  tabs: readonly { value: Value; label: string; disabled?: boolean }[];
  value: Value;
  onChange: (value: Value) => void;
}) {
  const rail = useRef<HTMLDivElement>(null);
  return <div ref={rail} className="tab-rail" role="tablist" aria-label={label}>
    {tabs.map((tab) => <button key={tab.value} type="button" role="tab" id={tabId(group, tab.value)}
      aria-selected={tab.value === value} aria-controls={panelId(group, tab.value)}
      tabIndex={tab.value === value ? 0 : -1} disabled={tab.disabled}
      onClick={() => onChange(tab.value)}
      onKeyDown={(event) => {
        const enabled = tabs.filter((item) => !item.disabled);
        const index = enabled.findIndex((item) => item.value === tab.value);
        let next: number;
        switch (event.key) {
          case "ArrowLeft": next = (index + enabled.length - 1) % enabled.length; break;
          case "ArrowRight": next = (index + 1) % enabled.length; break;
          case "Home": next = 0; break;
          case "End": next = enabled.length - 1; break;
          default: return;
        }
        event.preventDefault();
        const nextTab = enabled[next];
        rail.current?.querySelector<HTMLButtonElement>("#" + tabId(group, nextTab.value))?.focus();
        onChange(nextTab.value);
      }}>{tab.label}</button>)}
  </div>;
}
