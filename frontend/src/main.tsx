import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.tsx";

// アプリケーションのエントリポイント。
// #root 要素へ React ツリーをマウントする。
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
