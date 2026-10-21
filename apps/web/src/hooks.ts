import { useCallback, useEffect, useRef, useState } from "react";
import { loadSnapshot } from "./lib";
import type { Snapshot, Theme } from "./types";

export function useLab() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [connection, setConnection] = useState<
    "connecting" | "online" | "offline"
  >("connecting");
  const [refreshing, setRefreshing] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const refresh = useCallback(async (force = false) => {
    if (controller.current && !controller.current.signal.aborted) {
      if (!force) return;
      controller.current.abort();
    }
    const current = new AbortController();
    controller.current = current;
    const timeout = setTimeout(
      () => current.abort(new Error("API timeout")),
      7000,
    );
    setRefreshing(true);
    try {
      const result = await loadSnapshot(current.signal);
      if (mounted.current && current === controller.current) {
        setSnapshot(result);
        setConnection("online");
      }
    } catch {
      if (mounted.current && current === controller.current)
        setConnection("offline");
    } finally {
      clearTimeout(timeout);
      if (current === controller.current) {
        controller.current = null;
        if (mounted.current) setRefreshing(false);
      }
    }
  }, []);
  useEffect(() => {
    mounted.current = true;
    void refresh();
    const interval = setInterval(() => {
      if (!document.hidden) void refresh();
    }, 2000);
    const onVisible = () => {
      if (!document.hidden) void refresh();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      mounted.current = false;
      controller.current?.abort();
      clearInterval(interval);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refresh]);
  return { snapshot, connection, refreshing, refresh };
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const saved = localStorage.getItem("forge-theme");
      return saved === "light" || saved === "system" ? saved : "dark";
    } catch {
      return "dark";
    }
  });
  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      document.documentElement.dataset.theme =
        theme === "system" ? (media.matches ? "dark" : "light") : theme;
    };
    apply();
    try {
      localStorage.setItem("forge-theme", theme);
    } catch {
      /* Private browsing may disable storage. */
    }
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [theme]);
  return { theme, setTheme };
}
