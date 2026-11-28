import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import type { PublicConfig } from "./types";

// Defaults match backend defaults; real values are fetched from /api/config on load.
const DEFAULTS: PublicConfig = {
  app_name: "Lumen LMS",
  max_upload_mb: 10,
  allowed_extensions: [".pdf", ".docx"],
  email_configured: false,
  reset_token_minutes: 30,
  max_attempts: 5,
  attachment_extensions: [".pdf", ".docx", ".pptx", ".xlsx", ".zip"],
};

const ConfigContext = createContext<PublicConfig>(DEFAULTS);

export function ConfigProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState(DEFAULTS);
  useEffect(() => {
    api.config().then(setConfig).catch(() => undefined);
  }, []);
  return <ConfigContext.Provider value={config}>{children}</ConfigContext.Provider>;
}

export const useConfig = () => useContext(ConfigContext);
