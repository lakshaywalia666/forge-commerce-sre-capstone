import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import {
  ArrowUpRight,
  Box,
  Check,
  CircleAlert,
  Copy,
  LoaderCircle,
  SearchX,
  X,
} from "lucide-react";
import { statusLabel, statusTone } from "./lib";
import type { Status } from "./types";

export function StatusBadge({ status }: { status: Status }) {
  return (
    <span className={`status-badge ${statusTone(status)}`}>
      <span
        className={`status-dot ${["building", "deploying", "queued"].includes(status) ? "pulse" : ""}`}
      />
      {statusLabel(status)}
    </span>
  );
}
export function AppIcon({
  name,
  large = false,
}: {
  name: string;
  large?: boolean;
}) {
  return (
    <span
      className={`app-icon ${name.includes("worker") ? "violet" : name.includes("payment") ? "gold" : name.includes("web") ? "blue" : "orange"} ${large ? "large" : ""}`}
    >
      <Box size={large ? 25 : 18} strokeWidth={1.7} />
    </span>
  );
}
export function EmptyState({
  title = "No matches found",
  children,
}: {
  title?: string;
  children: ReactNode;
}) {
  return (
    <div className="empty-state">
      <SearchX size={28} />
      <h3>{title}</h3>
      <p>{children}</p>
    </div>
  );
}
export function PanelTitle({
  title,
  eyebrow,
  action,
}: {
  title: string;
  eyebrow?: string;
  action?: ReactNode;
}) {
  return (
    <div className="panel-title">
      <div>
        {eyebrow && <span className="eyebrow">{eyebrow}</span>}
        <h2>{title}</h2>
      </div>
      {action}
    </div>
  );
}
export function Dialog({
  title,
  children,
  onClose,
  drawer = false,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  drawer?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const root = document.getElementById("root");
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    if (root) root.inert = true;
    const focusable = () =>
      Array.from(
        ref.current?.querySelectorAll<HTMLElement>(
          'button:not(:disabled), input:not(:disabled), select:not(:disabled), a[href], [tabindex="0"]',
        ) ?? [],
      );
    (
      ref.current?.querySelector<HTMLElement>("[data-autofocus]") ??
      focusable()[0] ??
      ref.current
    )?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        close.current();
      }
      if (event.key === "Tab") {
        const targets = focusable();
        if (!targets.length) {
          event.preventDefault();
          return;
        }
        const first = targets[0],
          last = targets[targets.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = originalOverflow;
      if (root) root.inert = false;
      document.removeEventListener("keydown", onKey);
      previous?.focus();
    };
  }, []);
  return createPortal(
    <div
      className={`dialog-backdrop ${drawer ? "drawer-backdrop" : ""}`}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={ref}
        className={`dialog ${drawer ? "drawer" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
      >
        <div className="dialog-heading">
          <h2 id={titleId}>{title}</h2>
          <button
            className="icon-button"
            onClick={onClose}
            aria-label="Close dialog"
          >
            <X size={19} />
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}
export function CopyButton({ text, label }: { text: string; label: string }) {
  const button = useRef<HTMLButtonElement>(null);
  return (
    <button
      ref={button}
      className="icon-button"
      aria-label={label}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          if (button.current) button.current.title = "Copied";
        } catch {
          if (button.current) button.current.title = "Clipboard unavailable";
        }
      }}
    >
      <Copy size={15} />
    </button>
  );
}
export function Notice({
  children,
  tone = "info",
}: {
  children: ReactNode;
  tone?: "info" | "warn";
}) {
  return (
    <div className={`notice ${tone}`}>
      <CircleAlert size={17} />
      <div>{children}</div>
    </div>
  );
}
export function InlineLink({
  children,
  onClick,
}: {
  children: ReactNode;
  onClick: () => void;
}) {
  return (
    <button className="text-button" onClick={onClick}>
      {children}
      <ArrowUpRight size={14} />
    </button>
  );
}
export function Spinner() {
  return <LoaderCircle className="spin" size={17} aria-hidden="true" />;
}
export function ChecklistItem({
  done,
  children,
}: {
  done: boolean;
  children: ReactNode;
}) {
  return (
    <div className={`checklist-item ${done ? "done" : ""}`}>
      <span className="check-box">{done && <Check size={12} />}</span>
      {children}
    </div>
  );
}
