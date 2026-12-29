import { PolicyProvider } from "./hooks/usePolicy";
import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { LanguageProvider } from "./i18n/LanguageContext";
import "./index.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <LanguageProvider>
      <PolicyProvider>
        <App />
      </PolicyProvider>
    </LanguageProvider>
  </React.StrictMode>
);
